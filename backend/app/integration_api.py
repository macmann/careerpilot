"""Web configuration for external providers and search geography."""

from collections import Counter
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request

from app.candidate import candidate, scope, version
from app.db import audit, config, engine, now
from app.discovery import enqueue, publish
from app.external_adapters import MCP, pages
from app.geography import CITIES, COUNTRIES, DOMAIN, Geography, locations, search_plan
from app.gmail import authorized_token, gmail_call, mailbox_row
from app.integration_http import IntegrationError
from app.integration_models import integrations, mailboxes, usage
from app.integration_schemas import ConnectionTest, IntegrationInput, IntegrationSettings
from app.integration_store import (
    SOURCES,
    Meter,
    change_health,
    delete_secret,
    get_secret,
    lookup,
    put_secret,
    shared_provider,
    validate_configuration,
)
from app.job_models import descriptions, discovery_runs, listings, vacancies
from app.models import runs
from app.platform_services import active_service_account, allowances_for
from app.security import DB, Actor, rate_limit

router = APIRouter()


def view(db, actor, row):
    try:
        has_credentials = bool(get_secret(db, actor, row.id))
    except IntegrationError:
        has_credentials = False
    return {
        "id": row.id,
        "provider": row.provider,
        "name": row.name,
        "enabled": row.enabled,
        "revision": row.revision,
        "settings": row.settings,
        "health": row.health,
        "has_credentials": has_credentials,
        "shared": row.platform_version is not None,
        "capabilities": SOURCES[row.provider],
    }


@router.get("/integrations")
def list_integrations(actor: Actor, db: DB):
    owner = candidate(db, actor)
    rows = db.execute(
        sa.select(integrations)
        .where(
            scope(integrations, owner),
            integrations.c.deleted_at.is_(None),
        )
        .order_by(integrations.c.created_at)
        .limit(30)
    ).mappings()
    allowed = allowances_for(db, actor.user_id).get("discovery_providers")
    available = [
        {"provider": name, "name": item.value["name"]}
        for name in SOURCES
        for item in [shared_provider(db, name)]
        if item
        and item.value["enabled"]
        and (name == "gmail" or allowed is None or name in allowed)
    ]
    return {
        "available": available,
        "items": [view(db, actor, row) for row in rows],
        "providers": SOURCES,
        "restricted": ["Indeed MCP", "JSearch", "Direct LinkedIn, Indeed and Stepstone search"],
    }


@router.get("/integrations/field-schemas")
def schemas(actor: Actor):
    return {
        "provider": IntegrationSettings.model_json_schema(),
        "geography": Geography.model_json_schema(),
    }


@router.get("/integrations/{identifier:uuid}")
def get_integration(identifier: UUID, actor: Actor, db: DB):
    return view(db, actor, lookup(db, candidate(db, actor), identifier))


@router.post("/integrations", status_code=201)
@router.put("/integrations/{identifier:uuid}")
def save_integration(
    data: IntegrationInput, request: Request, actor: Actor, db: DB, identifier: UUID | None = None
):
    owner = candidate(db, actor, lock=True, create=True)
    old = lookup(db, owner, identifier, lock=True) if identifier else None
    platform = shared_provider(db, data.provider)
    use_shared = bool(platform and (not old or old.platform_version is not None))
    if use_shared:
        allowed = allowances_for(db, actor.user_id).get("discovery_providers")
        if (
            not active_service_account(db, owner)
            or not platform.value["enabled"]
            or (data.provider != "gmail" and allowed is not None and data.provider not in allowed)
        ):
            raise HTTPException(403, "The platform provider is unavailable for this account")
        if data.secret is not None or data.application_id is not None:
            raise HTTPException(403, "Provider credentials are managed by the platform")
        personal = data.settings.model_dump(mode="json")
        settings = platform.value["settings"].copy()
        if data.provider == "gmail":
            personal_fields = {
                "mailbox_email",
                "monitor",
                "interval_minutes",
                "lookback_days",
                "included_labels",
                "excluded_labels",
                "senders",
                "subject_keywords",
                "allow_ai_alert_title_parsing",
            }
            settings.update(
                {
                    key: value
                    for key, value in personal.items()
                    if key in personal_fields or key.startswith("recruitment_")
                }
            )
        data = data.model_copy(update={"settings": IntegrationSettings.model_validate(settings)})
    elif not actor.platform_admin:
        # Keep existing personal Gmail authorizations and their filters available.
        if (
            not old
            or data.provider != "gmail"
            or old.platform_version is not None
            or data.secret is not None
            or data.application_id is not None
        ):
            raise HTTPException(403, "Choose a provider made available by the platform")
        data = data.model_copy(
            update={
                "settings": data.settings.model_copy(
                    update={
                        "client_id": old.settings["client_id"],
                        "endpoint": old.settings["endpoint"],
                    }
                )
            }
        )
    if not old and use_shared:
        archived = db.scalar(
            sa.select(integrations.c.id).where(
                scope(integrations, owner),
                integrations.c.provider == data.provider,
                integrations.c.platform_version.is_not(None),
                integrations.c.deleted_at.is_(None),
            )
        )
        if archived:
            raise HTTPException(409, "Edit your existing shared provider subscription")
    if old and old.provider != data.provider:
        raise HTTPException(422, "Create a separate instance to change provider type")
    if (
        not old
        and db.scalar(
            sa.select(sa.func.count())
            .select_from(integrations)
            .where(
                scope(integrations, owner),
                integrations.c.deleted_at.is_(None),
            )
        )
        >= 30
    ):
        raise HTTPException(409, "Archive an integration before adding more")
    secret = (
        {"secret": "configured", "application_id": "configured"}
        if use_shared and platform.encrypted_secret
        else (get_secret(db, actor, identifier) if old and not use_shared else {})
    )
    sensitive_change = bool(
        old
        and any(
            old.settings.get(key) != getattr(data.settings, key)
            for key in ("endpoint", "client_id", "mailbox_email")
        )
    )
    if sensitive_change and secret and data.secret is None and not use_shared:
        raise HTTPException(422, "Replace the credential when changing the endpoint or mailbox")
    if data.secret is not None:
        value = data.secret.get_secret_value()
        if any(ord(char) < 33 or ord(char) > 126 for char in value):
            raise HTTPException(422, "Enter a credential without whitespace or control characters")
        secret["secret"] = value
    if data.application_id is not None:
        secret["application_id"] = data.application_id.get_secret_value()
    validate_configuration(data.provider, data.settings, secret, data.enabled)
    changed = (
        sensitive_change
        or data.secret is not None
        or not old
        or (use_shared and old.platform_version != platform.version)
    )
    status = "disabled" if not data.enabled else "configured"
    health = {"authorized": data.authorized, "status": status}
    if old and data.enabled and not changed and old.enabled:
        health = {**old.health, "authorized": data.authorized}
    values = {
        "name": data.name,
        "platform_version": platform.version if use_shared else None,
        "enabled": data.enabled,
        "revision": old.revision + 1 if old else 1,
        "settings": data.settings.model_dump(mode="json"),
        "health": health,
        "updated_at": now(),
    }
    if old:
        db.execute(integrations.update().where(integrations.c.id == identifier).values(**values))
    else:
        identifier = db.scalar(
            integrations.insert()
            .values(
                candidate_id=owner,
                provider=data.provider,
                **values,
            )
            .returning(integrations.c.id)
        )
    if (data.secret is not None or data.application_id is not None) and secret:
        put_secret(db, actor, identifier, secret)
    if old and data.provider == "gmail" and changed:
        delete_secret(db, actor, identifier, "oauth")
        db.execute(
            mailboxes.update()
            .where(mailboxes.c.integration_id == identifier)
            .values(
                checkpoint={},
                next_sync_at=None,
            )
        )
    elif data.provider == "gmail" and data.enabled and data.settings.monitor:
        db.execute(
            mailboxes.update()
            .where(
                mailboxes.c.integration_id == identifier,
                mailboxes.c.next_sync_at.is_(None),
            )
            .values(next_sync_at=now())
        )
    if (
        old
        and data.provider == "gmail"
        and (
            changed
            or any(
                old.settings.get(key) != values["settings"][key]
                for key in (
                    "recruitment_labels",
                    "recruitment_senders",
                    "recruitment_excluded_labels",
                    "recruitment_subjects",
                    "recruitment_lookback_days",
                    "recruitment_monitor",
                )
            )
        )
    ):
        db.execute(
            mailboxes.update()
            .where(mailboxes.c.integration_id == identifier)
            .values(
                recruitment_checkpoint={},
                next_recruitment_at=None,
            )
        )
    audit(db, request.state.correlation, "integration.saved", "integration", actor, identifier)
    return view(db, actor, lookup(db, owner, identifier))


@router.delete("/integrations/{identifier:uuid}", status_code=204)
@router.delete("/integrations/{identifier:uuid}/credentials", status_code=204)
def remove_integration(identifier: UUID, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    row = lookup(db, owner, identifier, lock=True)
    if row.provider == "gmail" and get_secret(db, actor, row.id, "oauth"):
        raise HTTPException(
            409, "Disconnect the mailbox before deleting the integration or its credential"
        )
    delete_secret(db, actor, identifier)
    remove = not request.url.path.endswith("/credentials")
    db.execute(
        integrations.update()
        .where(integrations.c.id == identifier)
        .values(
            deleted_at=now() if remove else None,
            enabled=False,
            revision=row.revision + 1,
            health={"status": "disabled", "authorized": row.health.get("authorized", False)},
            updated_at=now(),
        )
    )
    audit(
        db,
        request.state.correlation,
        "integration.archived" if remove else "integration.credentials_deleted",
        "integration",
        actor,
        identifier,
    )


@router.post("/integrations/{identifier:uuid}/enable")
@router.post("/integrations/{identifier:uuid}/disable")
def toggle(identifier: UUID, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    row = lookup(db, owner, identifier, lock=True)
    enabled = request.url.path.endswith("/enable")
    if enabled and not row.health.get("authorized"):
        raise HTTPException(409, "Confirm permission in the integration settings first")
    if (
        enabled
        and row.provider in {"mcp", "rest"}
        and row.platform_version is None
        and not actor.platform_admin
    ):
        raise HTTPException(403, "Administrator approval is required for custom endpoints")
    if enabled:
        try:
            secret = get_secret(db, actor, identifier)
        except IntegrationError as error:
            raise HTTPException(409, str(error)) from None
        validate_configuration(
            row.provider, IntegrationSettings.model_validate(row.settings), secret, enabled
        )
    db.execute(
        integrations.update()
        .where(integrations.c.id == identifier)
        .values(
            enabled=enabled,
            revision=row.revision + 1,
            updated_at=now(),
            health={**row.health, "status": "configured" if enabled else "disabled"},
        )
    )
    audit(
        db,
        request.state.correlation,
        "integration.enabled" if enabled else "integration.disabled",
        "integration",
        actor,
        identifier,
    )
    return {"enabled": enabled}


def load_connection(actor, identifier, provider=None):
    with engine.begin() as db:
        owner = candidate(db, actor)
        row = lookup(db, owner, identifier)
        if provider and row.provider != provider:
            raise HTTPException(404, "Integration type does not match")
        if not row.health.get("authorized"):
            raise HTTPException(409, "Confirm provider permission before connecting")
        try:
            secret = get_secret(db, actor, identifier)
        except IntegrationError as error:
            raise HTTPException(409, str(error)) from None
    return owner, row, secret


@router.post("/integrations/{identifier:uuid}/test")
@router.post("/integrations/mcp/{identifier}/test-tool")
def test_connection(identifier: UUID, data: ConnectionTest, request: Request, actor: Actor):
    rate_limit(f"integration-test:{actor.user_id}", 20, 3600)
    owner, row, secret = load_connection(actor, identifier)
    meter = Meter(owner, row, remaining=5, allow_disabled=True)
    try:
        if row.provider == "gmail":
            token = authorized_token(actor, owner, row, meter)
            output = gmail_call(meter, token, "profile")
            result = {
                "status": "connected",
                "capability": "read-only mailbox profile",
                "account": output.get("emailAddress"),
            }
        elif row.provider == "mcp" and not row.settings.get("search_tool"):
            client = MCP(meter, IntegrationSettings.model_validate(row.settings), secret)
            client.connect()
            result = {"status": "connected", "capability": "MCP initialization"}
        else:
            query = {
                "keywords": data.keywords,
                "country": row.settings.get("country"),
                "city": data.location,
                "radius_km": 0,
                "max_age_hours": None,
            }
            postings, malformed = next(pages(meter, row, secret, query))
            if not meter.count:
                raise IntegrationError(
                    "unsupported", "The integration does not support this search market"
                )
            result = {
                "status": "connected",
                "capability": "search",
                "results": len(postings),
                "malformed": malformed,
            }
    except IntegrationError as error:
        result = {"status": error.status, "message": str(error)}
    except (ValueError, KeyError, TypeError):
        result = {
            "status": "configuration_error",
            "message": "Check the credentials and provider mappings",
        }
    with engine.begin() as db:
        change_health(
            db,
            row,
            result["status"],
            last_test_at=now().isoformat(),
            test_capability=result.get("capability"),
            last_error=result.get("message"),
        )
        audit(
            db,
            request.state.correlation,
            "integration.connection_tested",
            "integration",
            actor,
            identifier,
            {"status": result["status"]},
        )
    return result


@router.get("/integrations/mcp/{identifier}/tools")
@router.post("/integrations/mcp/{identifier}/connect")
def mcp_tools(identifier: UUID, actor: Actor):
    rate_limit(f"integration-test:{actor.user_id}", 20, 3600)
    owner, row, secret = load_connection(actor, identifier, "mcp")
    try:
        client = MCP(
            Meter(owner, row, remaining=4, allow_disabled=True),
            IntegrationSettings.model_validate(row.settings),
            secret,
        )
        client.connect()
        tools = client.tools()
    except IntegrationError as error:
        raise HTTPException(409, str(error)) from None
    except KeyError:
        raise HTTPException(422, "Save the MCP bearer token first") from None
    return [
        {
            "name": tool["name"],
            "description": str(tool.get("description", ""))[:1000],
            "input_schema": tool["inputSchema"],
        }
        for tool in tools
    ]


@router.get("/integrations/{identifier:uuid}/usage")
@router.get("/discovery/usage")
def request_history(
    actor: Actor,
    db: DB,
    identifier: UUID | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    owner = candidate(db, actor)
    query = sa.select(usage).where(scope(usage, owner))
    if identifier:
        lookup(db, owner, identifier)
        query = query.where(usage.c.integration_id == identifier)
    return [
        dict(row)
        for row in db.execute(
            query.order_by(
                usage.c.created_at.desc(),
                usage.c.id,
            )
            .limit(limit)
            .offset(offset)
        ).mappings()
    ]


@router.get("/discovery/providers")
def discovery_providers(actor: Actor, db: DB):
    return list_integrations(actor, db)


@router.get("/discovery/provider-statistics")
def statistics(actor: Actor, db: DB):
    owner = candidate(db, actor)
    since = now().replace(hour=0, minute=0, second=0, microsecond=0)
    totals = db.execute(
        sa.select(
            usage.c.integration_id,
            sa.func.count().label("requests"),
            sa.func.count().filter(usage.c.created_at >= since).label("requests_today"),
            sa.func.count().filter(usage.c.estimated_usd.is_(None)).label("unknown_cost_requests"),
            sa.func.sum(usage.c.estimated_usd).label("estimated_usd"),
        )
        .where(scope(usage, owner))
        .group_by(usage.c.integration_id)
    ).mappings()
    by_provider = {str(row.integration_id): dict(row) for row in totals}
    provenance = listings.c.details["integration_id"].as_string()
    complete = descriptions.c.metadata["complete"].as_boolean().is_(True)
    coverage = db.execute(
        sa.select(
            provenance.label("provider"),
            sa.func.count().label("source_listings"),
            sa.func.count(sa.distinct(vacancies.c.id)).label("unique_vacancies"),
            sa.func.count(sa.distinct(vacancies.c.id)).filter(complete).label("complete_jds"),
        )
        .join(vacancies, vacancies.c.id == listings.c.job_id)
        .outerjoin(
            descriptions,
            sa.cast(descriptions.c.id, sa.String) == vacancies.c.decision["jd_id"].as_string(),
        )
        .where(scope(listings, owner), scope(vacancies, owner), provenance.is_not(None))
        .group_by(provenance)
    ).mappings()
    for item in coverage:
        record = by_provider.setdefault(
            item.provider, {"integration_id": item.provider, "requests": 0}
        )
        record.update(
            {
                "source_listings": item.source_listings,
                "unique_vacancies": item.unique_vacancies,
                "complete_jds": item.complete_jds,
            }
        )
    return list(by_provider.values())


@router.post("/discovery/providers/{identifier}/run", status_code=202)
@router.post("/integrations/gmail/{identifier}/sync", status_code=202)
def run_provider(identifier: UUID, request: Request, actor: Actor):
    rate_limit(f"discovery-run:{actor.user_id}", 30, 3600)
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        row = lookup(db, owner, identifier)
        if request.url.path.endswith("/sync") and row.provider != "gmail":
            raise HTTPException(404, "Gmail integration not found")
        if row.provider == "gmail" and not mailbox_row(db, owner, identifier):
            raise HTTPException(409, "Connect the Gmail mailbox before synchronizing")
        execution = enqueue(db, actor, owner, request.state.correlation, external_id=identifier)
    if not publish(execution) and not config.scheduler_enabled:
        with engine.begin() as db:
            db.execute(
                runs.update()
                .where(runs.c.id == execution, runs.c.status == "queued")
                .values(
                    status="failed",
                    completed_at=now(),
                    error_summary="The task broker is unavailable",
                )
            )
        raise HTTPException(503, "The task broker is unavailable")
    return {"id": execution, "status": "queued"}


@router.get("/integrations/gmail/{identifier}/sync-history")
def sync_history(
    identifier: UUID,
    actor: Actor,
    db: DB,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    owner = candidate(db, actor)
    lookup(db, owner, identifier)
    source = f"gmail:{identifier}"
    rows = db.execute(
        sa.select(
            discovery_runs.c.execution_id,
            discovery_runs.c.created_at,
            discovery_runs.c.report,
            runs.c.status.label("execution_status"),
        )
        .join(runs)
        .where(
            scope(discovery_runs, owner),
            discovery_runs.c.configuration["external"].contains(
                [{"id": str(identifier), "provider": "gmail"}]
            ),
        )
        .order_by(discovery_runs.c.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).mappings()
    return [{**dict(row), "source_report": row.report["sources"].get(source)} for row in rows]


@router.get("/geography/countries")
def countries(actor: Actor, q: str = Query("", max_length=80)):
    return [
        {"code": code, "name": value}
        for code, value in COUNTRIES.items()
        if q.casefold() in f"{code} {value}".casefold()
    ]


@router.get("/geography/cities")
def cities(country: str, actor: Actor, q: str = Query("", max_length=80)):
    return [
        {"name": name, "country": country.upper()}
        for name in CITIES.get(country.upper(), ())
        if q.casefold() in name.casefold()
    ]


@router.get("/preferences/locations")
def get_locations(actor: Actor, db: DB):
    return locations(db, candidate(db, actor))


@router.put("/preferences/locations")
def save_locations(data: Geography, request: Request, actor: Actor, db: DB):
    if any(item.country not in COUNTRIES for item in data.targets):
        raise HTTPException(422, "Select a valid ISO country code")
    owner = candidate(db, actor, lock=True, create=True)
    revision = version(db, owner, DOMAIN, data.model_dump(mode="json"))
    from app.assessment_store import recalculate_recent

    recalculate_recent(db, owner)
    audit(
        db,
        request.state.correlation,
        "discovery.locations_saved",
        "candidate",
        actor,
        owner,
        {"version": revision},
    )
    return data


@router.get("/discovery/location-plan")
def preview_plan(actor: Actor, db: DB):
    from app.candidate import configuration

    owner = candidate(db, actor)
    roles = configuration(db, owner, "jobs")["roles"]
    plan = search_plan([{"keywords": role} for role in roles], locations(db, owner), 50)
    return {
        "queries": plan,
        "locations_per_country": dict(Counter(item["country"] for item in plan)),
    }


@router.get("/integrations/gmail/{identifier}/labels")
def gmail_labels(identifier: UUID, actor: Actor):
    rate_limit(f"integration-test:{actor.user_id}", 20, 3600)
    owner, row, _secret = load_connection(actor, identifier, "gmail")
    meter = Meter(owner, row, remaining=3)
    try:
        token = authorized_token(actor, owner, row, meter)
        output = gmail_call(meter, token, "labels")
    except IntegrationError as error:
        raise HTTPException(409, str(error)) from None
    return [
        {"id": item["id"], "name": item["name"]}
        for item in output.get("labels", [])[:150]
        if isinstance(item, dict) and "id" in item and "name" in item
    ]
