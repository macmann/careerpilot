"""Platform administration for account lifecycle and shared service allowances."""

import secrets
from typing import Annotated, Literal
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import EmailStr, Field
from sqlalchemy.dialects.postgresql import insert

from app.candidate_schemas import Strict
from app.db import audit, now
from app.integration_schemas import IntegrationInput, Provider
from app.models import (
    ai_usage,
    candidate_versions,
    memberships,
    platform_allowances,
    profiles,
    sessions,
    users,
    workspaces,
)
from app.platform_services import effective_ai_allowance, lock_ai, shared
from app.qa_models import qa_runs
from app.security import DB, Actor, PlatformAdmin, hasher

router = APIRouter(prefix="/platform")


class CandidateAccount(Strict):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)


class CandidateStatus(Strict):
    status: Literal["active", "disabled"]


class AIAllowance(Strict):
    daily_usd: float | None = Field(None, ge=0, le=1e6)
    monthly_usd: float | None = Field(None, ge=0, le=1e6)
    daily_requests: int | None = Field(None, ge=0, le=100_000)
    discovery_providers: list[Provider] | None = Field(None, max_length=9)


def live_candidate():
    return sa.and_(
        users.c.platform_admin.is_(False),
        ~sa.exists(
            sa.select(memberships.c.user_id)
            .join(
                qa_runs,
                qa_runs.c.test_workspace_id == memberships.c.workspace_id,
            )
            .where(memberships.c.user_id == users.c.id)
        ),
    )


def managed_account(db, user_id):
    row = db.execute(
        sa.select(users.c.id, users.c.platform_admin, users.c.status)
        .where(users.c.id == user_id, live_candidate())
        .with_for_update()
    ).one_or_none()
    if not row or row.platform_admin:
        raise HTTPException(404, "Candidate account not found")
    return row


def temporary_password():
    return secrets.token_urlsafe(24)


@router.post("/users", status_code=201)
def provision(data: CandidateAccount, request: Request, actor: PlatformAdmin, db: DB):
    password = temporary_password()
    user_id = db.scalar(
        insert(users)
        .values(
            email=data.email.lower(),
            display_name=data.display_name,
            status="active",
            password_hash=hasher.hash(password),
            must_change_password=True,
        )
        .on_conflict_do_nothing(index_elements=[users.c.email])
        .returning(users.c.id)
    )
    if user_id is None:
        raise HTTPException(409, "An account already uses this email")
    workspace_id = db.scalar(
        workspaces.insert()
        .values(
            name="Personal workspace",
            status="active",
        )
        .returning(workspaces.c.id)
    )
    db.execute(memberships.insert().values(workspace_id=workspace_id, user_id=user_id, role="user"))
    audit(db, request.state.correlation, "platform.candidate_created", "user", actor, user_id)
    return {"id": user_id, "temporary_password": password}


@router.get("/users")
def accounts(
    actor: PlatformAdmin,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    day = now().replace(hour=0, minute=0, second=0, microsecond=0)
    candidate_usage = ai_usage.join(profiles, ai_usage.c.candidate_id == profiles.c.id)
    uses_today = sa.and_(profiles.c.owner_user_id == users.c.id, ai_usage.c.created_at >= day)
    request_count = (
        sa.select(sa.func.count())
        .select_from(candidate_usage)
        .where(uses_today)
        .correlate(users)
        .scalar_subquery()
    )
    estimated_cost = (
        sa.select(sa.func.sum(ai_usage.c.estimated_cost))
        .select_from(candidate_usage)
        .where(uses_today)
        .correlate(users)
        .scalar_subquery()
    )
    confirmed = sa.exists(
        sa.select(profiles.c.id).where(
            profiles.c.owner_user_id == users.c.id,
            sa.select(candidate_versions.c.value["confirmed"].as_boolean())
            .where(
                candidate_versions.c.candidate_id == profiles.c.id,
                candidate_versions.c.domain == "onboarding",
            )
            .order_by(candidate_versions.c.version.desc())
            .limit(1)
            .correlate(profiles)
            .scalar_subquery(),
        )
    )
    return [
        dict(row)
        for row in db.execute(
            sa.select(
                users.c.id,
                users.c.email,
                users.c.display_name,
                users.c.status,
                users.c.last_login_at,
                users.c.must_change_password,
                confirmed.label("onboarded"),
                platform_allowances.c.value.label("allowance"),
                request_count.label("requests_today"),
                estimated_cost.label("estimated_usd_today"),
            )
            .outerjoin(platform_allowances, users.c.id == platform_allowances.c.user_id)
            .where(live_candidate())
            .order_by(users.c.email)
            .limit(limit)
            .offset(offset)
        ).mappings()
    ]


@router.patch("/users/{user_id}")
def status(user_id: UUID, data: CandidateStatus, request: Request, actor: PlatformAdmin, db: DB):
    lock_ai(db)
    managed_account(db, user_id)
    db.execute(
        users.update().where(users.c.id == user_id).values(status=data.status, updated_at=now())
    )
    if data.status == "disabled":
        db.execute(sessions.delete().where(sessions.c.user_id == user_id))
    audit(
        db,
        request.state.correlation,
        "platform.candidate_status",
        "user",
        actor,
        user_id,
        {"status": data.status},
    )
    return {"id": user_id, "status": data.status}


@router.post("/users/{user_id}/reset")
def reset(user_id: UUID, request: Request, actor: PlatformAdmin, db: DB):
    lock_ai(db)
    managed_account(db, user_id)
    password = temporary_password()
    db.execute(
        users.update()
        .where(users.c.id == user_id)
        .values(
            password_hash=hasher.hash(password),
            must_change_password=True,
            updated_at=now(),
        )
    )
    db.execute(sessions.delete().where(sessions.c.user_id == user_id))
    audit(db, request.state.correlation, "platform.candidate_reset", "user", actor, user_id)
    return {"id": user_id, "temporary_password": password}


@router.put("/users/{user_id}/allowance")
def set_allowance(user_id: UUID, data: AIAllowance, request: Request, actor: PlatformAdmin, db: DB):
    lock_ai(db)
    managed_account(db, user_id)
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(913781032)))
    values = data.model_dump()
    db.execute(
        insert(platform_allowances)
        .values(user_id=user_id, value=values)
        .on_conflict_do_update(
            index_elements=[platform_allowances.c.user_id], set_={"value": values}
        )
    )
    audit(db, request.state.correlation, "platform.allowance_saved", "user", actor, user_id)
    return values


def usage_totals(db, *filters):
    day = now().replace(hour=0, minute=0, second=0, microsecond=0)
    return dict(
        db.execute(
            sa.select(
                sa.func.count().label("requests"),
                sa.func.sum(ai_usage.c.estimated_cost).label("estimated_usd"),
                sa.func.count()
                .filter(ai_usage.c.estimated_cost.is_(None))
                .label("unknown_cost_requests"),
            ).where(ai_usage.c.created_at >= day, *filters)
        )
        .mappings()
        .one()
    )


@router.get("/overview")
def overview(actor: PlatformAdmin, db: DB):
    counts = (
        db.execute(
            sa.select(
                sa.func.count().label("registered"),
                sa.func.count().filter(users.c.status == "active").label("active"),
            ).where(live_candidate())
        )
        .mappings()
        .one()
    )
    from app.integration_models import integrations, usage
    from app.integration_store import SOURCES, shared_provider

    day = now().replace(hour=0, minute=0, second=0, microsecond=0)
    provider_usage = db.execute(
        sa.select(
            integrations.c.provider,
            sa.func.count().label("requests"),
            sa.func.sum(usage.c.estimated_usd).label("estimated_usd"),
        )
        .join_from(usage, integrations, usage.c.integration_id == integrations.c.id)
        .where(usage.c.created_at >= day)
        .group_by(integrations.c.provider)
    ).mappings()
    provider = shared(db, "ai-provider")
    telegram = shared(db, "telegram")
    return {
        **counts,
        "today": usage_totals(db),
        "discovery_today": [dict(row) for row in provider_usage],
        "services": {
            "ai": bool(provider and provider.value["enabled"] and provider.encrypted_secret),
            "telegram": bool(telegram and telegram.encrypted_secret),
            "providers": [
                name
                for name in SOURCES
                if (entry := shared_provider(db, name)) and entry.value["enabled"]
            ],
        },
    }


@router.get("/usage")
def my_usage(actor: Actor, db: DB):
    owners = sa.select(profiles.c.id).where(
        profiles.c.workspace_id == actor.workspace_id,
        profiles.c.owner_user_id == actor.user_id,
    )
    budget = shared(db, "ai-budgets")
    return {
        "allowance": effective_ai_allowance(db, actor.user_id, budget.value if budget else {}),
        "today": usage_totals(db, ai_usage.c.candidate_id.in_(owners)),
    }


@router.get("/providers")
def providers(actor: PlatformAdmin, db: DB):
    from app.gmail import SCOPE, callback_url
    from app.integration_store import SOURCES, shared_provider

    return [
        {
            "provider": name,
            "configuration": row.value if row else None,
            "has_credentials": bool(row and row.encrypted_secret),
            **({"callback_url": callback_url(), "scope": SCOPE} if name == "gmail" else {}),
        }
        for name in SOURCES
        for row in [shared_provider(db, name)]
    ]


@router.put("/providers/{provider}")
def configure_provider(
    provider: Provider, data: IntegrationInput, request: Request, actor: PlatformAdmin, db: DB
):
    import json

    from app.integration_store import shared_provider, validate_configuration
    from app.platform_services import save_shared
    from app.vault import cipher

    if provider != data.provider:
        raise HTTPException(422, "Provider does not match the requested configuration")
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(913781032)))
    previous = shared_provider(db, provider)
    secret = (
        json.loads(cipher.decrypt(previous.encrypted_secret))
        if previous and previous.encrypted_secret
        else {}
    )
    clean = data.settings.model_dump(mode="json")
    if provider == "gmail":
        clean.update(mailbox_email=None, monitor=False, recruitment_monitor=False)
    if (
        previous
        and secret.get("secret")
        and data.secret is None
        and any(
            previous.value["settings"].get(field) != clean[field]
            for field in ("client_id", "endpoint")
        )
    ):
        raise HTTPException(
            422, "Replace the credential when changing the OAuth client or endpoint"
        )
    for field in ("secret", "application_id"):
        value = getattr(data, field)
        if value is not None:
            plain = value.get_secret_value()
            if any(not 33 <= ord(char) <= 126 for char in plain):
                raise HTTPException(
                    422, "Enter a credential without whitespace or control characters"
                )
            secret[field] = plain
    settings = (
        data.settings.model_copy(
            update={"mailbox_email": "validation@example.test", "monitor": False}
        )
        if provider == "gmail"
        else data.settings
    )
    validate_configuration(provider, settings, secret, data.enabled)
    value = {"name": data.name, "enabled": data.enabled, "settings": clean}
    save_shared(
        db, f"integration:{provider}", value, cipher.encrypt(json.dumps(secret)) if secret else None
    )
    audit(
        db,
        request.state.correlation,
        "platform.discovery_provider_saved",
        "platform",
        actor,
        details={"provider": provider},
    )
    return {"provider": provider, **value, "has_credentials": bool(secret)}


class BotToken(Strict):
    token: str = Field(pattern=r"^[0-9]{5,20}:[A-Za-z0-9_-]{20,100}$")


@router.get("/telegram")
def telegram_provider(actor: PlatformAdmin, db: DB):
    row = shared(db, "telegram")
    return {"bot_name": row.value["username"] if row else None}


@router.put("/telegram")
def configure_telegram(data: BotToken, request: Request, actor: PlatformAdmin, db: DB):
    import re
    from hashlib import sha256

    from app.platform_services import save_shared
    from app.telegram_delivery import TelegramError, call
    from app.vault import cipher

    db.execute(sa.select(sa.func.pg_advisory_xact_lock(913781033)))
    try:
        bot = call(data.token, "getMe", {})
        username = bot["username"]
        if not bot["is_bot"] or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
            raise ValueError
    except (TelegramError, KeyError, ValueError, TypeError):
        raise HTTPException(502, "Telegram could not verify the bot") from None
    fingerprint = sha256(data.token.encode()).hexdigest()
    from app.recruitment_models import telegram

    if db.scalar(sa.select(sa.exists().where(telegram.c.token_hash == fingerprint))):
        raise HTTPException(
            409,
            "Use a dedicated platform bot. This bot is already paired as a legacy personal service",
        )
    current = shared(db, "telegram")
    if not current or current.value["fingerprint"] != fingerprint:
        save_shared(
            db,
            "telegram",
            {"username": username, "fingerprint": fingerprint},
            cipher.encrypt(data.token),
        )
        audit(db, request.state.correlation, "platform.telegram_saved", "platform", actor)
    return {"bot_name": username}


class PlatformPolicy(Strict):
    maximum_mode: Literal["discovery", "assessment", "preparation", "supervised", "authorized"] = (
        "supervised"
    )
    daily_vacancies: int = Field(150, ge=1, le=1000)
    daily_applications: int = Field(5, ge=1, le=20)


@router.get("/policy")
def policy_view(actor: Actor, db: DB):
    row = shared(db, "policy")
    return row.value if row else PlatformPolicy().model_dump()


@router.put("/policy")
def policy_update(data: PlatformPolicy, request: Request, actor: PlatformAdmin, db: DB):
    from app.platform_services import save_shared

    values = data.model_dump()
    save_shared(db, "policy", values)
    audit(db, request.state.correlation, "platform.policy_saved", "platform", actor)
    return values


@router.post("/providers/{provider}/test")
def test_shared_provider(provider: Provider, request: Request, actor: PlatformAdmin):
    from app.candidate import candidate
    from app.db import engine
    from app.integration_api import test_connection
    from app.integration_models import integrations
    from app.integration_schemas import ConnectionTest
    from app.integration_store import shared_provider

    if provider == "gmail":
        raise HTTPException(409, "Test Gmail by connecting an authorized mailbox")
    with engine.begin() as db:
        row = shared_provider(db, provider)
        if not row or not row.value["enabled"]:
            raise HTTPException(409, "Enable the platform provider before testing")
        owner = candidate(db, actor, lock=True, create=True)
        existing = db.scalar(
            sa.select(integrations.c.id).where(
                integrations.c.candidate_id == owner,
                integrations.c.provider == provider,
                integrations.c.platform_version == row.version,
                integrations.c.deleted_at.is_(None),
            )
        )
        identifier = existing
        if not identifier:
            stale_subscription = db.scalar(
                sa.select(integrations.c.id).where(
                    integrations.c.candidate_id == owner,
                    integrations.c.provider == provider,
                    integrations.c.platform_version.is_not(None),
                    integrations.c.deleted_at.is_(None),
                )
            )
            if stale_subscription:
                raise HTTPException(409, "Refresh your own provider subscription before testing")
            identifier = db.scalar(
                integrations.insert()
                .values(
                    provider=provider,
                    candidate_id=owner,
                    platform_version=row.version,
                    name=row.value["name"],
                    enabled=False,
                    revision=1,
                    settings=row.value["settings"],
                    health={"authorized": True, "status": "testing"},
                )
                .returning(integrations.c.id)
            )
    try:
        return test_connection(identifier, ConnectionTest(), request, actor)
    finally:
        if not existing:
            with engine.begin() as db:
                db.execute(
                    integrations.update()
                    .where(integrations.c.id == identifier)
                    .values(
                        enabled=False,
                        deleted_at=now(),
                    )
                )
