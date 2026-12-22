"""A compact presentation of existing candidate settings and agent controls."""

import json
import re
from time import monotonic
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field, SecretStr

from app import agent_api, ai_provider, assessment_store, gmail, integration_api, personal_ai
from app.agent_policy import AgentPolicy, effective_agent_policy, get_agent
from app.candidate import candidate, candidate_snapshot, configuration, scope, summary, version
from app.candidate_jobs import acquire_ai_budget, budget_cost, usage_values
from app.candidate_schemas import Documents, Strict
from app.db import audit, config, now
from app.integration_models import integrations
from app.integration_schemas import IntegrationInput, IntegrationSettings
from app.integration_store import get_secret, shared_provider
from app.models import ai_usage, profiles, runs, settings
from app.platform_services import lock_ai, shared
from app.resources import read_settings
from app.security import DB, Actor, rate_limit
from app.vault import cipher

router = APIRouter(prefix="/easy")


class KeyInput(Strict):
    api_key: SecretStr | None = Field(None, min_length=1, max_length=4096)


class Choice(KeyInput):
    model: str
    approve_test: Literal[True]


def discover(db, actor, owner, data):
    rate_limit(f"openai-check:{actor.user_id}", 20, 3600)
    if data.api_key:
        key = data.api_key.get_secret_value()
    else:
        saved = personal_ai.secret(db, owner)
        key = cipher.decrypt(saved) if saved else ""
    if not re.fullmatch(r"[!-~]+", key):
        raise HTTPException(422, "Enter an OpenAI API key without spaces.")
    result = ai_provider.provider_request(ai_provider.OPENAI_URL, key, "/models") or {}
    listed = result.get("data")
    if not isinstance(listed, list):
        raise ai_provider.ProviderError(
            "Could not retrieve OpenAI models. Check connectivity and retry."
        )
    models = {
        k: v
        for k, v in personal_ai.MODELS.items()
        if any(isinstance(i, dict) and i.get("id") == k for i in listed)
    }
    if not models:
        raise ai_provider.AccessError(
            "This key has no supported chat models. Check project access and billing."
        )
    return key, models


@router.post("/models")
def models(data: KeyInput, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=not data.api_key)
    try:
        _, options = discover(db, actor, owner, data)
        if not data.api_key:
            selected = personal_ai.selection(db, owner)
            if selected and selected.value.get("model") not in options:
                lock_ai(db)
                personal_ai.rejected(
                    db, owner, "Your saved model is no longer available. Choose another."
                )
        return {"models": options, "recommended": "gpt-6-luna" if "gpt-6-luna" in options else None}
    except ai_provider.ProviderError as exc:
        if not data.api_key and isinstance(exc, ai_provider.AccessError):
            lock_ai(db)
            personal_ai.rejected(db, owner, exc)
            return {"error": str(exc)}
        raise HTTPException(422, str(exc)) from None


def probe(db, actor, owner, request, key, model):
    """Meter even unsuccessful format checks. No candidate content leaves the server."""
    acquire_ai_budget(db, owner)
    task = "connection-check"
    budget = configuration(db, owner, "ai-budgets")
    price = budget_cost(db, owner, budget, model, 512, 512, task=task)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": 'Return only this JSON object: {"ok":true}'}],
        "response_format": {"type": "json_object"},
        "max_completion_tokens": 512,
    }
    started = monotonic()
    error = None
    result = {}
    try:
        result = ai_provider.provider_request(
            ai_provider.OPENAI_URL, key, "/chat/completions", 30, payload
        )
        if json.loads(result["choices"][0]["message"]["content"]).get("ok") is not True:
            raise ValueError
    except ai_provider.ProviderError as exc:
        if isinstance(exc, ai_provider.AccessError):
            current = personal_ai.selection(db, owner)
            if (
                current
                and current.value["source"] == "personal"
                and current.value["model"] == model
                and cipher.decrypt(personal_ai.secret(db, owner)) == key
            ):
                personal_ai.rejected(db, owner, exc)
        error = str(exc)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        error = "This model did not return the required JSON. Try another listed model."
    usage, cost = usage_values(result or {}, price)
    if not error and (not usage or not {"prompt_tokens", "completion_tokens"} <= usage.keys()):
        error = "Model did not report token usage. Choose another model."
    run = db.scalar(
        runs.insert()
        .values(
            workspace_id=actor.workspace_id,
            user_id=actor.user_id,
            run_type=task,
            status="failed" if error else "succeeded",
            trigger_type="manual",
            correlation_id=request.state.correlation,
            started_at=now(),
            completed_at=now(),
        )
        .returning(runs.c.id)
    )
    db.execute(
        ai_usage.insert().values(
            candidate_id=owner,
            execution_id=run,
            task=task,
            provider=personal_ai.DOMAIN,
            model=model,
            usage=usage,
            estimated_cost=cost,
            duration_ms=round((monotonic() - started) * 1000),
            success=not error,
        )
    )
    return error


@router.post("/openai")
def connect(data: Choice, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True, create=True)
    try:
        key, options = discover(db, actor, owner, data)
        if data.model not in options:
            raise HTTPException(
                409, "This key cannot access that model. Check available models again."
            )
        error = probe(db, actor, owner, request, key, data.model)
    except ai_provider.ProviderError as exc:
        raise HTTPException(422, str(exc)) from None
    if error:
        return {"error": error + ". Your previous AI selection is unchanged."}
    personal_ai.replace(db, actor, owner, "personal", key, data.model, list(options))
    audit(db, request.state.correlation, "openai.connected", "candidate", actor, owner)
    return {"connected": True}


def platform_ready(db):
    connection = shared(db, "ai-connection")
    provider = shared(db, "ai-provider")
    return bool(
        connection
        and connection.value.get("status") == "connected"
        and provider
        and provider.value["enabled"]
        and provider.encrypted_secret
    )


@router.post("/source/{source}")
def switch(source: Literal["platform", "disabled"], request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True, create=True)
    lock_ai(db)
    if source == "platform" and not platform_ready(db):
        raise HTTPException(409, "Platform AI is unavailable. Contact the administrator.")
    personal_ai.replace(db, actor, owner, source)
    audit(db, request.state.correlation, "openai." + source, "candidate", actor, owner)
    return {"source": source}


def inbox(db, owner):
    return (
        db.execute(
            sa.select(integrations)
            .where(
                scope(integrations, owner),
                integrations.c.provider == "gmail",
                integrations.c.deleted_at.is_(None),
            )
            .order_by(integrations.c.enabled.desc(), integrations.c.created_at, integrations.c.id)
            .limit(1)
        )
        .mappings()
        .first()
    )


class Mail(Strict):
    email: str = Field(min_length=3, max_length=250, pattern=r"^[^@\s]+@[^@\s]+$")
    recruitment: bool = False


@router.post("/gmail")
def authorize(data: Mail, request: Request, response: Response, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True, create=True)
    row = inbox(db, owner)
    if row:
        if (
            not row.enabled
            or data.email.casefold() != (row.settings.get("mailbox_email") or "").casefold()
        ):
            raise HTTPException(409, "Review your existing mailbox in Connected accounts.")
        identifier = row.id
    else:
        if not shared_provider(db, "gmail"):
            raise HTTPException(409, "Ask the administrator to configure Google sign-in.")
        value = IntegrationInput(
            provider="gmail",
            name="Gmail job alerts",
            enabled=True,
            authorized=True,
            settings=IntegrationSettings(
                mailbox_email=data.email,
                monitor=True,
                included_labels=["INBOX"],
                interval_minutes=30,
                recruitment_monitor=data.recruitment,
                recruitment_labels=["INBOX"] if data.recruitment else [],
                recruitment_subjects=[
                    "application",
                    "interview",
                    "recruitment",
                    "offer",
                    "Bewerbung",
                    "Vorstellungsgespräch",
                    "Einladung",
                ]
                if data.recruitment
                else [],
                recruitment_interval_minutes=30,
            ),
        )
        identifier = integration_api.save_integration(value, request, actor, db)["id"]
    return gmail.start_oauth(identifier, request, response, actor, db)


def mailbox(db, actor, owner):
    row = inbox(db, owner)
    shared_app = shared_provider(db, "gmail")
    enabled = bool(shared_app and shared_app.value["enabled"] and shared_app.encrypted_secret)
    if not row:
        return {"available": enabled, "connected": False}
    box = gmail.mailbox_row(db, owner, row.id)
    authorized = bool(box and get_secret(db, actor, row.id, "oauth"))
    available = row.enabled and (
        row.platform_version is None or (enabled and shared_app.version == row.platform_version)
    )
    return {
        "id": row.id,
        "available": available,
        "authorized": authorized,
        "connected": bool(
            available
            and authorized
            and row.health.get("status")
            not in {"authentication_required", "authentication_expired", "authorization_restricted"}
        ),
        "email": box.email if authorized else row.settings.get("mailbox_email"),
        "monitor": row.settings.get("monitor"),
        "recruitment": row.settings.get("recruitment_monitor"),
        "last": box.last_sync_at if box else None,
        "next": box.next_sync_at if box else None,
        "health": row.health.get("status"),
    }


def recommended(db, actor, owner):
    # A saved application timezone takes precedence over the onboarding profile.
    zone = db.scalar(
        sa.select(settings.c.value["timezone"].as_string()).where(
            settings.c.workspace_id == actor.workspace_id,
            settings.c.user_id == actor.user_id,
            settings.c.namespace == "general",
        )
    )
    if not zone and owner:
        zone = db.scalar(sa.select(profiles.c.timezone).where(profiles.c.id == owner))
    return AgentPolicy(
        timezone=zone or config.default_timezone,
        from_time="00:00",
        until_time="00:00",
        new_vacancy_limit=30,
        assessment_limit=6,
        document_limit=3,
        application_limit=3,
        pending_limit=5,
        submission_limit=1,
    )


@router.get("/mailbox")
def home_mail(db: DB, actor: Actor):
    return mailbox(db, actor, candidate(db, actor))


@router.get("")
def status(db: DB, actor: Actor):
    owner = candidate(db, actor)
    row = get_agent(db, owner)
    policy = AgentPolicy.model_validate(row.policy) if row else recommended(db, actor, owner)
    profile = summary(db, owner)
    personal = personal_ai.selection(db, owner)
    choice = personal.value if personal else {"source": "platform"}
    mail = mailbox(db, actor, owner)
    checks = profile["checks"]
    missing = []
    for field, label, href in [
        ("personal_details", "Verify your personal details", "/profile?tab=personal"),
        (
            "professional_history",
            "Verify professional experience or skills",
            "/profile?tab=experience",
        ),
        ("languages", "Confirm your languages", "/profile?tab=languages"),
        ("target_roles", "Choose target roles", "/settings?tab=strategy"),
        ("professional_threshold", "Set your match threshold", "/settings?tab=assessment"),
    ]:
        if not checks[field] and (
            field != "professional_threshold"
            or candidate_snapshot(db, owner, field.replace("_", "-"))
        ):
            missing.append({"label": label, "href": href})
    if profile["pending_count"] or profile["reconfirmation_count"]:
        missing.append({"label": "Review outstanding evidence", "href": "/decisions"})
    if not profile["active_cv"] and policy.mode not in {"discovery", "assessment"}:
        missing.append({"label": "Upload a master CV", "href": "/profile?tab=documents"})
    assessment = candidate_snapshot(db, owner, assessment_store.SETTINGS)
    documents = candidate_snapshot(db, owner, "documents")
    if assessment and not assessment.value["consent"]:
        missing.append(
            {"label": "Review saved assessment consent", "href": "/settings?tab=assessment"}
        )
    warnings = []
    if not config.scheduler_enabled:
        warnings.append("Scheduled processing is unavailable. Contact your administrator.")
    if not read_settings(db, actor).execution_enabled:
        warnings.append("Ask your administrator to enable workspace execution.")

    return {
        "default_easy": bool(candidate_snapshot(db, owner, "easy-limits"))
        or (not row and not actor.platform_admin and not documents and not assessment),
        "source": choice["source"],
        "message": choice.get("message"),
        "connected": profile["provider_status"] == "connected",
        "platform": platform_ready(db),
        "model": personal_ai.MODELS.get(profile["model"], profile["model"]),
        "mail": mail,
        "state": row.state if row else "unconfigured",
        "mode": effective_agent_policy(db, policy).mode,
        "missing": missing if policy.mode != "discovery" else [],
        "warnings": warnings,
        "needs_consent": not assessment or not documents,
        "custom": bool(row and not candidate_snapshot(db, owner, "easy-limits")),
    }


class Activation(Strict):
    consent: bool = False


@router.post("/{action}")
def apply(
    action: Literal["save", "start"], data: Activation, request: Request, actor: Actor, db: DB
):
    owner = candidate(db, actor, lock=True, create=True)
    row = get_agent(db, owner)
    if row and row.state == "active":
        raise HTTPException(409, "Pause the agent before changing its settings.")
    if not candidate_snapshot(db, owner, "professional-threshold"):
        version(db, owner, "professional-threshold", {"minimum": 75})
    for domain, value in [
        (assessment_store.SETTINGS, assessment_store.AssessmentSettings(consent=True)),
        (
            "documents",
            Documents(
                ai_consent=True,
                allowed_changes=["ordering", "skills_order", "summary"],
                cover_letter="when_accepted",
            ),
        ),
    ]:
        if not candidate_snapshot(db, owner, domain):
            if not data.consent:
                raise HTTPException(409, "Confirm AI processing before applying defaults.")
            version(db, owner, domain, value.model_dump(mode="json"))
    if not row:
        version(db, owner, "easy-limits", {"daily_requests": 30})
        agent_api.save(recommended(db, actor, owner), request, db, actor)
    audit(db, request.state.correlation, "easy.saved", "candidate", actor, owner)
    if action == "start":
        mail = mailbox(db, actor, owner)
        if not mail["connected"] or not mail["monitor"]:
            raise HTTPException(409, "Connect Gmail and enable job alerts before starting.")
        if row and row.policy["mode"] == "authorized":
            raise HTTPException(
                409, "Review the existing fixture authority in Advanced Configuration."
            )
        agent_api.control("activate", request, db, actor)
    return {"saved": True}
