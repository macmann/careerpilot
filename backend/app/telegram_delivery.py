"""Fixed-host Telegram client and durable at-most-one automatic send on ambiguity."""

import json
from datetime import datetime, time, timedelta
from http.client import HTTPSConnection
from uuid import UUID
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert

from app.application_models import application_events
from app.db import engine, now
from app.models import memberships, profiles, users, workspaces
from app.operations import app
from app.platform_services import shared
from app.recruitment_models import notifications, telegram
from app.vault import cipher

APPLICATION_NOTICES = {
    "auth_required": "Browser sign-in required.",
    "paused": "Browser intervention required.",
    "needs_input": "An application needs your input.",
    "prepared": "An application is ready for review.",
    "submitted": "Application submission confirmed.",
    "submission_uncertain": "An application needs submission verification.",
}


class TelegramError(Exception):
    def __init__(self, status, retry_after=0):
        self.status = status
        self.retry_after = retry_after


def call(token, method, payload):
    if method not in {"getMe", "getUpdates", "sendMessage"}:
        raise ValueError("Unsupported Telegram operation")
    connection = HTTPSConnection("api.telegram.org", timeout=8)
    try:
        connection.request(
            "POST",
            f"/bot{token}/{method}",
            json.dumps(payload),
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise TelegramError(0)
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TelegramError(0)
        if response.status >= 400 or not data.get("ok"):
            after = data.get("parameters", {}).get("retry_after", 0)
            raise TelegramError(
                response.status, min(3600, max(0, after)) if isinstance(after, int) else 0
            )
        return data["result"]
    except TelegramError:
        raise
    except Exception:  # noqa: BLE001
        # The URL contains a secret. Do not propagate transport exceptions or log it.
        raise TelegramError(0) from None
    finally:
        connection.close()


def resolved_bot_token(db, connection):
    if connection.platform_version is None:
        return connection.token
    platform = shared(db, "telegram")
    if platform and platform.version == connection.platform_version:
        return platform.encrypted_secret
    return None


def enqueue(db, owner, identity, category, body, *, due=None):
    connection = (
        db.execute(sa.select(telegram).where(telegram.c.candidate_id == owner))
        .mappings()
        .one_or_none()
    )
    if not connection or not connection.chat_id or not connection.preferences.get("enabled"):
        return
    if category != "test" and (
        category in connection.preferences.get("muted", [])
        or not connection.preferences.get(category, True)
    ):
        return
    db.execute(
        insert(notifications)
        .values(
            connection_id=connection.id,
            candidate_id=owner,
            identity=identity,
            category=category,
            body=body,
            due_at=delivery_time(connection.preferences, due or now())
            if category != "test"
            else now(),
            status="queued",
            attempts=0,
        )
        .on_conflict_do_nothing(index_elements=["connection_id", "identity"])
    )


def active_connection(db, identifier):
    return (
        db.execute(
            sa.select(telegram)
            .join(profiles, profiles.c.id == telegram.c.candidate_id)
            .join(users, users.c.id == profiles.c.owner_user_id)
            .join(workspaces, workspaces.c.id == profiles.c.workspace_id)
            .join(
                memberships,
                sa.and_(
                    memberships.c.user_id == users.c.id,
                    memberships.c.workspace_id == workspaces.c.id,
                ),
            )
            .where(
                telegram.c.id == identifier,
                profiles.c.status == "active",
                users.c.status == "active",
                ~users.c.must_change_password,
                workspaces.c.status == "active",
            )
            .with_for_update(of=telegram)
        )
        .mappings()
        .one_or_none()
    )


def delivery_time(preferences, instant):
    start, end = preferences.get("quiet_from"), preferences.get("quiet_until")
    if start is None or end is None or start == end:
        return instant
    zone = ZoneInfo(preferences.get("timezone", "Europe/Berlin"))
    local = instant.astimezone(zone)
    quiet = start <= local.hour < end if start < end else local.hour >= start or local.hour < end
    if not quiet:
        return instant
    day = local.date() + timedelta(days=int(start > end and local.hour >= start))
    return datetime.combine(day, time(end), tzinfo=zone)


@app.task(name="careerpilot.deliver_recruitment_notice", time_limit=30)
def deliver(identifier):
    identifier = UUID(identifier)
    with engine.begin() as db:
        item = (
            db.execute(
                notifications.update()
                .where(
                    notifications.c.id == identifier,
                    notifications.c.status == "queued",
                    notifications.c.due_at <= now(),
                )
                .values(status="sending", attempts=notifications.c.attempts + 1, due_at=now())
                .returning(notifications)
            )
            .mappings()
            .one_or_none()
        )
    if not item:
        return
    with engine.begin() as db:
        target = active_connection(db, item.connection_id)
        current = db.scalar(
            sa.select(notifications.c.status)
            .where(notifications.c.id == identifier)
            .with_for_update()
        )
        if current != "sending":
            return
        values = {"status": "cancelled"}
        token = resolved_bot_token(db, target) if target else None
        if token and target.chat_id and target.preferences.get("enabled"):
            try:
                result = call(
                    cipher.decrypt(token),
                    "sendMessage",
                    {"chat_id": target.chat_id, "text": item.body},
                )
                values = {
                    "status": "delivered",
                    "delivered_at": now(),
                    "provider_id": int(result["message_id"]),
                    "failure": None,
                }
            except TelegramError as error:
                if error.status == 429 and item.attempts < 4:
                    values = {
                        "status": "queued",
                        "due_at": now() + timedelta(seconds=max(30, error.retry_after)),
                        "failure": "rate_limited",
                    }
                else:
                    values = {
                        "status": "uncertain"
                        if not error.status or error.status >= 500
                        else "failed",
                        "failure": f"telegram_{error.status}"
                        if error.status
                        else "transport_unknown",
                    }
            except (TypeError, ValueError, KeyError):
                values = {"status": "uncertain", "failure": "receipt_unknown"}
        db.execute(notifications.update().where(notifications.c.id == identifier).values(**values))


def decision_link(key):
    from app.db import config

    return f"{config.app_base_url.rstrip('/')}/actions?decision={key}"


def collect_decisions(db):
    from fastapi import HTTPException

    from app.agent_api import interventions

    connections = db.execute(
        sa.select(telegram.c.id, profiles.c.owner_user_id.label("user_id"), profiles.c.workspace_id)
        .join(profiles, profiles.c.id == telegram.c.candidate_id)
        .where(telegram.c.chat_id.is_not(None), telegram.c.preferences["enabled"].as_boolean())
    )
    for actor in connections:
        try:
            with db.begin_nested():
                connection = active_connection(db, actor.id)
                if not connection:
                    continue
                for item in interventions(db, actor):
                    if item["lane"] != "attention":
                        continue
                    mail = item["code"] in {"association", "invitation"}
                    category = (
                        item["state"]
                        if mail or item["state"] in APPLICATION_NOTICES
                        else "action_required"
                    )
                    identifier = f"mail:{item['id']}" if mail else "decision:" + item["key"]
                    message = APPLICATION_NOTICES.get(category, "A decision needs your attention.")
                    enqueue(
                        db,
                        connection.candidate_id,
                        identifier,
                        category,
                        f"JobRovo: {message} {decision_link(item['key'])}",
                    )
        except HTTPException:
            continue


def collect_application_events(db):
    collect_decisions(db)
    lower = now() - timedelta(days=2)
    sent = sa.exists().where(
        notifications.c.connection_id == telegram.c.id,
        notifications.c.identity
        == sa.literal("app:") + sa.cast(application_events.c.id, sa.String),
    )
    recent = db.execute(
        sa.select(application_events)
        .join(
            telegram,
            telegram.c.candidate_id == application_events.c.candidate_id,
        )
        .where(
            application_events.c.event == "submitted",
            application_events.c.created_at >= lower,
            application_events.c.created_at >= telegram.c.created_at,
            telegram.c.chat_id.is_not(None),
            telegram.c.preferences["enabled"].as_boolean(),
            ~sent,
            ~sa.func.coalesce(
                telegram.c.preferences["muted"].op("?")(application_events.c.event), False
            ),
        )
        .order_by(application_events.c.created_at, application_events.c.id)
        .limit(100)
    ).mappings()
    for event in recent:
        enqueue(
            db,
            event.candidate_id,
            f"app:{event.id}",
            event.event,
            f"JobRovo: {APPLICATION_NOTICES[event.event]} Sign in for details.",
        )


def dispatch():
    from app.recruitment_analytics import queue_summaries
    from app.recruitment_mail import minimize_expired_subjects

    with engine.begin() as db:
        collect_application_events(db)
        queue_summaries(db)
        minimize_expired_subjects(db)
        db.execute(
            notifications.update()
            .where(
                notifications.c.status == "sending",
                notifications.c.due_at < now() - timedelta(minutes=2),
            )
            .values(status="uncertain", failure="worker_interrupted")
        )
        due = db.scalars(
            sa.select(notifications.c.id)
            .where(
                notifications.c.status == "queued",
                notifications.c.due_at <= now(),
            )
            .order_by(notifications.c.due_at)
            .limit(40)
        ).all()
    for identifier in due:
        try:
            deliver.apply_async(args=[str(identifier)], retry=False)
        except (OperationalError, RedisError, OSError):
            return
