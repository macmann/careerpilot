"""Candidate-facing recruitment inbox, analytics and Telegram settings."""

from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field, SecretStr, field_validator

from app.application_api import owned_application
from app.application_models import applications
from app.candidate import candidate, scope
from app.candidate_schemas import Strict
from app.db import audit, now, redis
from app.platform_services import active_service_account, save_shared, shared
from app.recruitment import PATTERNS, mail_notice
from app.recruitment_analytics import attribution, cohort
from app.recruitment_models import events, notifications, telegram
from app.security import DB, Actor, rate_limit
from app.telegram_delivery import TelegramError, call, enqueue, resolved_bot_token
from app.vault import cipher

router = APIRouter(prefix="/recruitment")
MANUAL = {
    "interview_completed",
    "interview_confirmed",
    "offer_accepted",
    "offer_declined",
    "withdrawn",
    "closed",
    "review",
    *PATTERNS,
}


class Association(Strict):
    application_id: UUID | None = None
    reject: bool = False


class Outcome(Strict):
    category: str = Field(max_length=40)
    occurred_at: datetime | None = None
    interview_at: datetime | None = None


class TelegramSettings(Strict):
    token: SecretStr | None = None
    enabled: bool = False
    daily: bool = False
    weekly: bool = False
    timezone: str = "Europe/Berlin"
    muted: set[str] = Field(default_factory=set, max_length=50)
    quiet_from: int | None = Field(None, ge=0, le=23)
    quiet_until: int | None = Field(None, ge=0, le=23)

    @field_validator("timezone")
    @classmethod
    def zone(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("Choose a valid time zone") from error
        return value


@router.get("/events")
def inbox(
    db: DB,
    actor: Actor,
    kind: Literal["all", "unmatched", "interviews"] = "all",
    event: UUID | None = None,
    offset: int = Query(0, ge=0),
):
    owner = candidate(db, actor)
    query = (
        sa.select(
            events,
            applications.c.manifest["title"].as_string().label("vacancy"),
            applications.c.state.label("execution_state"),
        )
        .outerjoin(
            applications,
            sa.and_(
                applications.c.id == events.c.application_id, applications.c.candidate_id == owner
            ),
        )
        .where(scope(events, owner), events.c.category != "unrelated")
    )
    if event:
        query = query.where(events.c.id == event)
    if kind == "unmatched":
        query = query.where(events.c.association.in_(("unmatched", "ambiguous", "probable")))
    if kind == "interviews":
        query = query.where(events.c.category.startswith("interview_"))
    rows = db.execute(
        query.order_by(
            sa.func.coalesce(events.c.occurred_at, events.c.created_at).desc(),
            events.c.id.desc(),
        )
        .offset(offset)
        .limit(50)
    ).mappings()
    return [dict(row) for row in rows]


@router.put("/events/{identifier}/association")
def link(identifier: UUID, data: Association, request: Request, db: DB, actor: Actor):
    owner = candidate(db, actor, lock=True)
    row = (
        db.execute(
            sa.select(events)
            .where(
                scope(events, owner),
                events.c.id == identifier,
                events.c.category != "unrelated",
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Recruitment event not found")
    if data.reject and data.application_id:
        raise HTTPException(422, "Choose an application or reject the association")
    application = owned_application(db, actor, data.application_id) if data.application_id else None
    status = "manual" if application else "rejected" if data.reject else "unmatched"
    db.execute(
        events.update()
        .where(events.c.id == identifier)
        .values(
            application_id=application.id if application else None,
            association=status,
        )
    )
    if application and row.category != "review":
        enqueue(
            db,
            owner,
            f"mail:{identifier}",
            row.category,
            mail_notice(row.category, owner, identifier, status),
        )
    audit(
        db,
        request.state.correlation,
        "recruitment.association",
        "recruitment_event",
        actor,
        identifier,
    )
    return {"association": status}


@router.get("/applications/{identifier}/timeline")
def timeline(identifier: UUID, db: DB, actor: Actor):
    row = owned_application(db, actor, identifier)
    records = db.execute(
        sa.select(
            events.c.id,
            events.c.category,
            events.c.occurred_at,
            events.c.evidence,
        )
        .where(
            scope(events, row.candidate_id),
            events.c.application_id == row.id,
            events.c.association.in_(("matched", "manual")),
        )
        .order_by(
            sa.func.coalesce(events.c.occurred_at, events.c.created_at).desc(), events.c.id.desc()
        )
        .limit(50)
    ).mappings()
    return [dict(item) for item in records]


@router.post("/applications/{identifier}/outcomes", status_code=201)
def outcome(identifier: UUID, data: Outcome, request: Request, db: DB, actor: Actor):
    application = owned_application(db, actor, identifier, lock=True)
    if data.category not in MANUAL:
        raise HTTPException(422, "Choose a recruitment outcome")
    if any(value and value.utcoffset() is None for value in (data.occurred_at, data.interview_at)):
        raise HTTPException(422, "Include a time zone for the event")
    event = (
        db.execute(
            events.insert()
            .values(
                candidate_id=application.candidate_id,
                application_id=identifier,
                category=data.category,
                association="manual",
                occurred_at=data.occurred_at or now(),
                evidence={
                    "source": "candidate",
                    **(
                        {"interview_at": data.interview_at.isoformat()} if data.interview_at else {}
                    ),
                },
            )
            .returning(events)
        )
        .mappings()
        .one()
    )
    audit(
        db,
        request.state.correlation,
        "recruitment.outcome_recorded",
        "recruitment_event",
        actor,
        event.id,
    )
    return dict(event)


@router.post("/events/{identifier}/reconcile")
def reconcile_email(identifier: UUID, request: Request, db: DB, actor: Actor):
    from app.application_api import reconcile

    row = (
        db.execute(
            sa.select(events).where(
                scope(events, candidate(db, actor)),
                events.c.id == identifier,
                events.c.category == "acknowledged",
                events.c.association.in_(("matched", "manual")),
                events.c.application_id.is_not(None),
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(409, "Associate an acknowledgement before checking a submission")
    # Only the existing provider receipt verifier can reconcile an execution.
    return reconcile(row.application_id, request, actor)


@router.post("/sync/{identifier}", status_code=202)
def sync_now(identifier: UUID, request: Request, actor: Actor):
    from app.db import engine
    from app.discovery import enqueue as queue_discovery
    from app.discovery import publish
    from app.gmail import mailbox_row
    from app.integration_store import lookup

    rate_limit(f"recruitment-mail:{actor.user_id}", 20, 3600)
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        row = lookup(db, owner, identifier)
        if (
            row.provider != "gmail"
            or not row.enabled
            or not row.settings.get("recruitment_monitor")
        ):
            raise HTTPException(409, "Enable recruitment monitoring for this Gmail account")
        if not mailbox_row(db, owner, identifier):
            raise HTTPException(409, "Connect the Gmail account first")
        execution = queue_discovery(
            db,
            actor,
            owner,
            request.state.correlation,
            trigger="recruitment",
            external_id=identifier,
        )
    publish(execution)
    return {"id": execution, "state": "queued"}


@router.get("/analytics")
def analytics(db: DB, actor: Actor, days: int = Query(30, ge=1, le=365)):
    owner = candidate(db, actor)
    end = now()
    start = end - timedelta(days=days)
    return {
        "start": start,
        "end": end,
        "real": cohort(db, owner, start, end),
        "fixture": cohort(db, owner, start, end, True),
        "attribution": attribution(db, owner, start, end),
    }


def connection(db, owner, *, lock=False):
    query = sa.select(telegram).where(scope(telegram, owner))
    return db.execute(query.with_for_update() if lock else query).mappings().one_or_none()


def cancel_pending(db, row):
    db.execute(
        notifications.update()
        .where(
            notifications.c.connection_id == row.id,
            notifications.c.status.in_(("queued", "sending")),
        )
        .values(status="cancelled")
    )


@router.get("/telegram")
def telegram_status(db: DB, actor: Actor):
    row = connection(db, candidate(db, actor))
    platform = shared(db, "telegram")
    ready = bool(row and resolved_bot_token(db, row))
    return {
        "bot_name": row.bot_name if ready else platform.value["username"] if platform else None,
        "paired": bool(ready and row.chat_id),
        "pending": bool(ready and row.pair_until and row.pair_until > now()),
        "preferences": row.preferences
        if row
        else TelegramSettings().model_dump(mode="json", exclude={"token"}),
    }


@router.put("/telegram")
def configure(data: TelegramSettings, request: Request, db: DB, actor: Actor):
    rate_limit(f"recruitment-telegram-settings:{actor.user_id}", 20, 3600)
    owner = candidate(db, actor, lock=True, create=True)
    if not owner:
        raise HTTPException(409, "Set up your candidate profile first")
    row = connection(db, owner, lock=True)
    preferences = data.model_dump(mode="json", exclude={"token"})
    updates = {"preferences": preferences}
    if data.token:
        raise HTTPException(403, "The Telegram bot is managed by the platform")
    platform = shared(db, "telegram")
    if not row or (row.platform_version is not None and not resolved_bot_token(db, row)):
        if not platform or not active_service_account(db, owner):
            raise HTTPException(409, "The platform Telegram service is unavailable")
        updates.update(
            platform_version=platform.version,
            bot_name=platform.value["username"],
            token=None,
            token_hash=None,
            chat_id=None,
            pair_hash=None,
            pair_until=None,
        )
        if row:
            cancel_pending(db, row)
    if row:
        db.execute(telegram.update().where(telegram.c.id == row.id).values(**updates))
        if not data.enabled:
            cancel_pending(db, row)
    else:
        db.execute(telegram.insert().values(candidate_id=owner, **updates))
    audit(db, request.state.correlation, "telegram.configuration", "candidate", actor, owner)
    return telegram_status(db, actor)


@router.post("/telegram/pair")
def pair(request: Request, db: DB, actor: Actor):
    rate_limit(f"recruitment-telegram-pair:{actor.user_id}", 10, 3600)
    owner = candidate(db, actor, lock=True)
    row = connection(db, owner, lock=True)
    if not row or not resolved_bot_token(db, row):
        raise HTTPException(409, "Save notification preferences to enable pairing")
    code = token_urlsafe(24)
    db.execute(
        telegram.update()
        .where(telegram.c.id == row.id)
        .values(
            pair_hash=sha256(code.encode()).hexdigest(),
            pair_until=now() + timedelta(minutes=10),
        )
    )
    audit(db, request.state.correlation, "telegram.pairing_started", "candidate", actor, owner)
    return {"url": f"https://t.me/{row.bot_name}?start={code}", "expires_in": 600}


@router.post("/telegram/pair/check")
def confirm_pair(request: Request, db: DB, actor: Actor):
    rate_limit(f"recruitment-telegram-pair-check:{actor.user_id}", 60, 3600)
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(913781033)))
    owner = candidate(db, actor, lock=True)
    row = connection(db, owner, lock=True)
    if row and row.chat_id and not row.pair_hash and resolved_bot_token(db, row):
        return {"paired": True}
    if not row or not row.pair_hash or row.pair_until <= now():
        raise HTTPException(409, "Start a new pairing request")
    if row.platform_version is not None:
        return check_shared_pairs(db, owner, row)
    cursor = f"careerpilot:telegram-updates:{row.token_hash}"
    offset = int(redis.get(cursor) or 0)
    try:
        updates = call(
            cipher.decrypt(row.token),
            "getUpdates",
            {"offset": offset, "allowed_updates": ["message"], "limit": 100},
        )
    except TelegramError:
        raise HTTPException(502, "Telegram could not check for pairing") from None
    for update in updates:
        offset = max(offset, update["update_id"] + 1)
        message = update.get("message", {})
        chat = message.get("chat", {})
        text = message.get("text", "")
        if chat.get("type") != "private" or message.get("from", {}).get("id") != chat.get("id"):
            continue
        command, _, code = text.partition(" ")
        if command not in {"/start", f"/start@{row.bot_name}"}:
            continue
        if sha256(code.encode()).hexdigest() != row.pair_hash:
            continue
        cancel_pending(db, row)
        db.execute(
            telegram.update()
            .where(telegram.c.id == row.id)
            .values(
                chat_id=chat["id"],
                pair_hash=None,
                pair_until=None,
            )
        )
        audit(db, request.state.correlation, "telegram.paired", "candidate", actor, owner)
        # Leave the successful update unacknowledged until the one-use database write commits.
        return {"paired": True}
    redis.set(cursor, str(offset), ex=3600)
    return {"paired": False}


def check_shared_pairs(db, owner, row):
    token = resolved_bot_token(db, row)
    if not token:
        raise HTTPException(
            409, "The platform Telegram bot changed. Save preferences and pair again"
        )
    cursor_domain = f"telegram-cursor:{row.platform_version}"
    cursor = shared(db, cursor_domain)
    offset = cursor.value["offset"] if cursor else 0
    try:
        updates = call(
            cipher.decrypt(token),
            "getUpdates",
            {"offset": offset, "allowed_updates": ["message"], "limit": 100},
        )
    except TelegramError:
        raise HTTPException(502, "Telegram could not check for pairing") from None
    for update in updates:
        offset = max(offset, update["update_id"] + 1)
        message = update.get("message", {})
        chat = message.get("chat", {})
        chat_id = chat.get("id")
        if (
            chat.get("type") != "private"
            or type(chat_id) is not int
            or message.get("from", {}).get("id") != chat_id
        ):
            continue
        command, _, code = message.get("text", "").partition(" ")
        if command not in {"/start", f"/start@{row.bot_name}"}:
            continue
        target = (
            db.execute(
                sa.select(telegram)
                .where(
                    telegram.c.platform_version == row.platform_version,
                    telegram.c.pair_hash == sha256(code.encode()).hexdigest(),
                    telegram.c.pair_until > now(),
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if not target or not active_service_account(db, target.candidate_id):
            continue
        used = db.scalar(
            sa.select(telegram.c.id).where(
                telegram.c.platform_version == row.platform_version,
                telegram.c.chat_id == chat_id,
                telegram.c.id != target.id,
            )
        )
        if used:
            continue
        cancel_pending(db, target)
        db.execute(
            telegram.update()
            .where(telegram.c.id == target.id)
            .values(
                chat_id=chat_id,
                pair_hash=None,
                pair_until=None,
            )
        )
    # A Telegram offset is acknowledged only on the next poll, after these changes commit.
    if updates:
        save_shared(db, cursor_domain, {"offset": offset})
    return {"paired": bool(connection(db, owner).chat_id)}


@router.delete("/telegram/pair")
def disconnect(request: Request, db: DB, actor: Actor):
    owner = candidate(db, actor, lock=True)
    row = connection(db, owner, lock=True)
    if row:
        cancel_pending(db, row)
        db.execute(
            telegram.update()
            .where(telegram.c.id == row.id)
            .values(chat_id=None, pair_hash=None, pair_until=None)
        )
        audit(db, request.state.correlation, "telegram.disconnected", "candidate", actor, owner)
    return {"paired": False}


@router.post("/telegram/test", status_code=202)
def test_notice(db: DB, actor: Actor):
    from uuid import uuid4

    rate_limit(f"recruitment-telegram-test:{actor.user_id}", 10, 3600)
    owner = candidate(db, actor)
    row = connection(db, owner)
    if not row or not row.chat_id or not row.preferences.get("enabled"):
        raise HTTPException(409, "Pair a Telegram chat and enable notifications first")
    enqueue(db, owner, f"test:{uuid4()}", "test", "JobRovo test notification.")
    return {"queued": True}


@router.get("/notifications")
def history(db: DB, actor: Actor):
    return [
        dict(row)
        for row in db.execute(
            sa.select(
                notifications.c.id,
                notifications.c.category,
                notifications.c.status,
                notifications.c.attempts,
                notifications.c.created_at,
                notifications.c.delivered_at,
                notifications.c.failure,
            )
            .where(scope(notifications, candidate(db, actor)))
            .order_by(
                notifications.c.created_at.desc(),
            )
            .limit(50)
        ).mappings()
    ]
