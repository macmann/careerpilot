"""Shared configuration, encrypted credentials, and provider request accounting."""

import json
from datetime import timedelta
from time import monotonic
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import HTTPException

from app.ai_provider import ProviderError
from app.candidate import scope
from app.db import engine, now, owned
from app.integration_http import IntegrationError, endpoint, request
from app.integration_models import integrations, usage
from app.integration_schemas import IntegrationSettings
from app.models import credentials, profiles, users
from app.platform_services import active_service_account, allowances_for, shared
from app.resources import save
from app.vault import cipher

SOURCES = {
    "adzuna": {
        "auth": "application ID and key",
        "pagination": True,
        "geography": ["country", "city", "radius"],
        "description": "partial",
    },
    "jooble": {"auth": "key", "pagination": True, "geography": ["city"], "description": "partial"},
    "arbeitnow": {
        "auth": "public",
        "pagination": True,
        "geography": ["local filters"],
        "description": "provider content",
    },
    "greenhouse": {
        "auth": "public board token",
        "pagination": False,
        "geography": ["local filters"],
        "description": "employer content",
    },
    "lever": {
        "auth": "public site identifier",
        "pagination": True,
        "geography": ["local filters"],
        "description": "employer content",
    },
    "personio": {
        "auth": "public employer XML feed",
        "pagination": False,
        "geography": ["local filters"],
        "description": "employer content",
    },
    "rest": {
        "auth": "optional bearer",
        "pagination": True,
        "geography": ["configured mapping"],
        "description": "partial",
    },
    "mcp": {
        "auth": "optional bearer",
        "pagination": True,
        "geography": ["configured mapping"],
        "description": "partial",
    },
    "gmail": {
        "auth": "Google OAuth 2.0 read-only",
        "pagination": True,
        "geography": ["native alerts"],
        "description": "metadata only",
    },
}
ADZUNA_COUNTRIES = frozenset(
    [
        "AT",
        "AU",
        "BE",
        "BR",
        "CA",
        "CH",
        "DE",
        "ES",
        "FR",
        "GB",
        "IN",
        "IT",
        "MX",
        "NL",
        "NZ",
        "PL",
        "SG",
        "US",
        "ZA",
    ]
)


def shared_provider(db, provider):
    return shared(db, f"integration:{provider}")


def platform_connection(db, row):
    user_id = db.scalar(
        sa.select(profiles.c.owner_user_id).where(profiles.c.id == row.candidate_id)
    )
    allowed = allowances_for(db, user_id).get("discovery_providers")
    if row.provider != "gmail" and allowed is not None and row.provider not in allowed:
        raise IntegrationError("disabled", "This provider is unavailable for your account")
    current = shared_provider(db, row.provider)
    if not current or not current.value["enabled"] or current.version != row.platform_version:
        raise IntegrationError(
            "disabled", "The shared provider changed. Re-enable it in Connected accounts"
        )
    return current


def lookup(db, owner, identifier, lock=False):
    query = sa.select(integrations).where(
        scope(integrations, owner),
        integrations.c.id == identifier,
        integrations.c.deleted_at.is_(None),
    )
    row = db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "Integration not found")
    return row


def active_integrations(db, owner, include_gmail=False):
    query = sa.select(integrations).where(
        scope(integrations, owner),
        integrations.c.deleted_at.is_(None),
        integrations.c.enabled,
    )
    if not include_gmail:
        query = query.where(integrations.c.provider != "gmail")
    return (
        db.execute(
            query.order_by(
                integrations.c.settings["priority"].as_integer().desc(),
                integrations.c.created_at,
            ).limit(30)
        )
        .mappings()
        .all()
    )


def secret_where(actor, identifier, kind):
    return sa.and_(
        owned(credentials, actor, "owner_user_id"),
        credentials.c.provider == f"external:{identifier}",
        credentials.c.credential_type == kind,
    )


def get_secret(db, actor, identifier, kind="configuration"):
    if kind == "configuration":
        row = (
            db.execute(
                sa.select(integrations)
                .join(profiles, profiles.c.id == integrations.c.candidate_id)
                .where(integrations.c.id == identifier, owned(profiles, actor, "owner_user_id"))
            )
            .mappings()
            .one_or_none()
        )
        if row and row.platform_version is not None:
            current = platform_connection(db, row)
            return (
                json.loads(cipher.decrypt(current.encrypted_secret))
                if current.encrypted_secret
                else {}
            )
    encoded = db.scalar(
        sa.select(credentials.c.encrypted_payload).where(
            secret_where(actor, identifier, kind),
        )
    )
    if encoded:
        return json.loads(cipher.decrypt(encoded))
    return {}


def put_secret(db, actor, identifier, value, kind="configuration"):
    save(
        db,
        credentials,
        actor,
        {
            "provider": f"external:{identifier}",
            "credential_type": kind,
            "status": "stored",
            "encrypted_payload": cipher.encrypt(json.dumps(value)),
            "updated_at": now(),
        },
        "provider",
        "credential_type",
        owner="owner_user_id",
    )


def delete_secret(db, actor, identifier, kind="configuration"):
    db.execute(credentials.delete().where(secret_where(actor, identifier, kind)))


def validate_configuration(provider, settings, secret, enabled):
    if provider == "adzuna" and settings.country not in ADZUNA_COUNTRIES:
        raise HTTPException(422, "Select a supported Adzuna market")
    if provider == "jooble" and not settings.country:
        raise HTTPException(422, "Select the Jooble market")
    if provider in {"greenhouse", "lever"} and not (settings.company and settings.board_account):
        raise HTTPException(422, "Enter the employer and public board identifier")
    if provider == "greenhouse" and settings.board_region != "global":
        raise HTTPException(422, "The Greenhouse adapter uses the global Job Board endpoint")
    if provider in {"mcp", "rest", "personio"}:
        if not settings.endpoint:
            raise HTTPException(422, "A public HTTPS endpoint is required")
        try:
            target = endpoint(settings.endpoint)
            if provider == "personio" and not target.hostname.endswith(
                (".jobs.personio.de", ".jobs.personio.com")
            ):
                raise IntegrationError(
                    "configuration_error", "Use an employer's Personio jobs domain"
                )
            if provider == "personio" and (
                target.path != "/xml" or target.query not in {"", "language=en", "language=de"}
            ):
                raise IntegrationError(
                    "configuration_error", "Use the documented Personio /xml feed"
                )
            if provider in {"mcp", "rest"} and target.query:
                raise IntegrationError("configuration_error", "Configure query mappings separately")
        except IntegrationError as error:
            raise HTTPException(422, str(error)) from None
    if provider == "gmail":
        if not settings.client_id or not settings.mailbox_email:
            raise HTTPException(
                422, "Enter the Google OAuth client ID and expected mailbox address"
            )
        if settings.monitor and not (settings.included_labels or settings.senders):
            raise HTTPException(
                422, "Monitoring requires at least one Gmail label or sender filter"
            )
    if not enabled:
        return
    needs_secret = provider in {"adzuna", "jooble", "gmail"} or (
        provider in {"mcp", "rest"} and settings.auth == "bearer"
    )
    if needs_secret and not secret.get("secret"):
        raise HTTPException(422, "Save the provider credential before enabling")
    if provider == "adzuna" and not secret.get("application_id"):
        raise HTTPException(422, "Save the Adzuna application ID before enabling")


def change_health(db, row, status, **values):
    db.execute(
        integrations.update()
        .where(
            integrations.c.id == row.id,
            integrations.c.revision == row.revision,
            integrations.c.deleted_at.is_(None),
        )
        .values(health={**row.health, "status": status, **values}, updated_at=now())
    )


class Meter:
    """Reserve each outbound request atomically and release the lock before network I/O."""

    def __init__(
        self,
        owner,
        row,
        *,
        execution=None,
        remaining=10,
        deadline=None,
        maximum=2 * 1024**2,
        allow_disabled=False,
    ):
        self.owner = owner
        self.row = row
        self.execution = execution
        self.remaining = remaining
        self.deadline = deadline if deadline is not None else monotonic() + 25
        self.maximum = maximum
        self.allow_disabled = allow_disabled
        self.count = 0
        self.mcp = None
        self.mcp_tools = None

    def reserve(self, operation):
        with engine.begin() as db:
            row = lookup(db, self.owner, self.row.id, lock=True)
            if not active_service_account(db, self.owner, allow_qa=row.platform_version is None):
                raise IntegrationError("disabled", "The candidate account is unavailable")
            if row.platform_version is None and row.provider in {"adzuna", "jooble", "rest", "mcp"}:
                platform_admin = db.scalar(
                    sa.select(users.c.platform_admin)
                    .join(
                        profiles,
                        profiles.c.owner_user_id == users.c.id,
                    )
                    .where(profiles.c.id == self.owner)
                )
                if not platform_admin:
                    raise IntegrationError(
                        "disabled", "This provider must be configured by the platform"
                    )
            if row.platform_version is not None:
                db.execute(sa.select(sa.func.pg_advisory_xact_lock(913781032)))
                platform_connection(db, row)
            if (not row.enabled and not self.allow_disabled) or row.revision != self.row.revision:
                raise IntegrationError(
                    "disabled", "Integration configuration changed during execution"
                )
            retry_at = row.health.get("retry_at")
            if retry_at and retry_at > now().isoformat():
                raise IntegrationError("rate_limited", "Provider cooldown is active")
            settings = IntegrationSettings.model_validate(row.settings)
            current = now().astimezone(ZoneInfo("UTC"))
            day = current.replace(hour=0, minute=0, second=0, microsecond=0)
            for limit, start in (
                (settings.daily_limit, day),
                (settings.monthly_limit, day.replace(day=1)),
            ):
                if (
                    limit is not None
                    and db.scalar(
                        sa.select(sa.func.count())
                        .select_from(usage)
                        .where(
                            usage.c.integration_id.in_(
                                sa.select(integrations.c.id).where(
                                    integrations.c.provider == row.provider,
                                    integrations.c.platform_version.is_not(None),
                                )
                            )
                            if row.platform_version is not None
                            else usage.c.integration_id == row.id,
                            usage.c.created_at >= start,
                        )
                    )
                    >= limit
                ):
                    raise IntegrationError(
                        "quota_exhausted", "Configured provider request quota reached"
                    )
            return db.scalar(
                usage.insert()
                .values(
                    candidate_id=self.owner,
                    integration_id=row.id,
                    execution_id=self.execution,
                    operation=operation,
                    outcome="reserved",
                    estimated_usd=settings.cost_per_request_usd,
                )
                .returning(usage.c.id)
            )

    def call(self, operation, url, method="GET", headers=None, body=None, event_id=None):
        remaining = self.deadline - monotonic()
        if self.remaining <= 0 or remaining <= 1:
            raise IntegrationError("limited", "Discovery request or execution limit reached")
        if body and len(body) > 32768:
            raise IntegrationError(
                "configuration_error", "Provider request exceeded the size limit"
            )
        usage_id = self.reserve(operation)
        self.remaining -= 1
        self.count += 1
        start = monotonic()
        failure = None
        try:
            result = request(
                url,
                method,
                headers,
                body,
                min(remaining, self.row.settings.get("timeout_seconds", 8)),
                self.maximum,
                event_id=event_id,
            )
        except (IntegrationError, ProviderError) as error:
            failure = error
        with engine.begin() as db:
            db.execute(
                usage.update()
                .where(usage.c.id == usage_id)
                .values(
                    outcome=failure.status
                    if isinstance(failure, IntegrationError)
                    else ("failed" if failure else "completed"),
                    duration_ms=round((monotonic() - start) * 1000),
                )
            )
            if isinstance(failure, IntegrationError) and failure.status == "rate_limited":
                change_health(
                    db,
                    self.row,
                    "rate_limited",
                    retry_at=(now() + timedelta(seconds=failure.retry_after or 60)).isoformat(),
                )
        if failure:
            raise failure
        return result
