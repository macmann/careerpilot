"""Candidate-triggered Lever review and delivery on the application outbox."""

import base64
import os
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, SecretStr

from app import lever
from app.agent_policy import get_agent
from app.application_api import (
    APPROVAL_TTL,
    finish,
    owned_application,
    require_approval,
    require_platform_submission_capacity,
    transition,
)
from app.application_models import application_events
from app.candidate import fingerprint
from app.candidate_schemas import Strict
from app.db import audit, config, engine, now, redis
from app.form_api import validate
from app.form_resolution import artifact, resolve, stage
from app.job_store import record
from app.lever import check
from app.models import platform_configuration
from app.platform_services import save_shared, shared
from app.security import DB, Actor, PlatformAdmin, rate_limit
from app.vault import cipher

router = APIRouter()
DOMAIN = "lever-supervised"
ROOT = "/application-executions/{identifier}/lever"


class Policy(Strict):
    url: str = Field(pattern="^" + lever.PATTERN + "$")
    employer: str = Field(min_length=1, max_length=150)
    enabled: bool
    standard_form_confirmed: bool
    api_key: SecretStr | None = None


@router.get("/platform/lever")
def status(actor: PlatformAdmin, db: DB):
    policy = shared(db, DOMAIN)
    return {
        "gates": lever.gates(),
        "policy": policy.value if policy else None,
        "credential": bool(policy and policy.encrypted_secret),
        "candidate": os.getenv("LEVER_USER", ""),
        "job": os.getenv("LEVER_JOB", ""),
    }


@router.put("/platform/lever")
def configure(body: Policy, request: Request, actor: PlatformAdmin, db: DB):
    value = body.model_dump(exclude={"api_key"})
    secret = body.api_key.get_secret_value() if body.api_key else ""
    if body.enabled:
        check(body.standard_form_confirmed and 8 <= len(secret) <= 512 and secret.isprintable())
    save_shared(db, DOMAIN, value, cipher.encrypt(secret) if body.enabled else None)
    audit(db, request.state.correlation, "lever.policy", "platform", actor)
    return {"enabled": body.enabled}


def permitted(db, actor, row):
    policy = shared(db, DOMAIN)
    agent = get_agent(db, row.candidate_id)
    check(
        not config.application_fixture_enabled
        and (not agent or agent.state == "active")
        and row.manifest["method"] == "manual"
        and not row.attempted_at
        and not row.preparation_only
        and row.manifest["destination"]["provider"] == "lever"
        and str(actor.user_id) == os.getenv("LEVER_USER")
        and str(row.job_id) == os.getenv("LEVER_JOB")
        and policy
        and policy.encrypted_secret
        and policy.value["enabled"]
        and policy.value["standard_form_confirmed"]
        and policy.value["url"] == row.manifest["destination"]["url"]
        and policy.value["employer"] == row.manifest["employer"]
        and record(db, row.candidate_id, row.job_id).state != "applied"
    )
    check(lever.gates()["verified"] and lever.gates()["connect"])
    return policy


def review(db, actor, row):
    policy = permitted(db, actor, row)
    source, inputs = validate(db, actor, row)
    url = policy.value["url"]
    ip = lever.address()
    posting = lever.request(url, ip)
    check(posting.get("text") == row.manifest["title"] and not row.manifest.get("supporting"))
    fields, facts, document, upload = material(db, actor, row, source, url)
    data = {
        "contract": lever.CONTRACT,
        "policy": policy.version,
        "url": url,
        "posting": fingerprint(posting),
        "ip": ip,
        "application": str(row.id),
        "workspace": str(actor.workspace_id),
        "candidate": str(row.candidate_id),
        "user": str(actor.user_id),
        "job": str(row.job_id),
        "employer": policy.value["employer"],
        "inputs": inputs,
        "manifest": row.manifest_key,
        "fields": fields,
        "facts": facts,
        "document": document,
        "operations": ["transfer", "submit"],
        "gates": lever.gates(),
    }
    return data, upload, policy


@router.get(ROOT)
def availability(identifier: UUID, actor: Actor, db: DB):
    row = owned_application(db, actor, identifier)
    try:
        permitted(db, actor, row)
    except HTTPException:
        return {"available": False}
    return {"available": row.state == "prepared"}


@router.post(ROOT + "/review")
def inspect(identifier: UUID, actor: Actor, db: DB):
    rate_limit(f"lever-read:{actor.user_id}", 12, 60)
    row = owned_application(db, actor, identifier, lock=True)
    check(row.state == "prepared")
    data, _, _ = review(db, actor, row)
    key = fingerprint(data)
    db.execute(
        application_events.insert().values(
            application_id=row.id,
            candidate_id=row.candidate_id,
            event="lever_review",
            details={"review": key},
        )
    )
    return {
        "review": key,
        "fields": data["fields"],
        "document": data["document"],
        "enabled": all(data["gates"].values()),
    }


class Approval(Strict):
    review: str = Field(pattern="^[0-9a-f]{64}$")
    transfer: bool = Field(strict=True)
    submit: bool = Field(strict=True)


@router.post(ROOT + "/submit", status_code=202)
def authorize(identifier: UUID, body: Approval, request: Request, actor: Actor):
    from app.application_worker import publish

    rate_limit(f"lever-submit:{actor.user_id}", 6, 3600)
    with engine.begin() as db:
        row = owned_application(db, actor, identifier, lock=True)
        check(
            row.state == "prepared"
            and body.transfer
            and body.submit
            and all(lever.gates().values())
        )
        data, _, _ = review(db, actor, row)
        check(
            fingerprint(data) == body.review
            and db.scalar(
                sa.select(application_events.c.id).where(
                    application_events.c.application_id == row.id,
                    application_events.c.event == "lever_review",
                    application_events.c.details["review"].as_string() == body.review,
                    application_events.c.created_at > now() - APPROVAL_TTL,
                )
            )
        )
        require_platform_submission_capacity(db, row, include_queued=True)
        instant = now()
        transition(
            db,
            request,
            actor,
            row,
            "queued",
            queued_at=instant,
            approval={
                "source": DOMAIN,
                "manifest_key": row.manifest_key,
                "user_id": str(actor.user_id),
                "approved_at": instant.isoformat(),
                "expires_at": (instant + APPROVAL_TTL).isoformat(),
                **body.model_dump(),
                "snapshot": data,
            },
        )
    publish(identifier)
    return {"state": "queued"}


def claim(db, actor, row, request):
    require_approval(row, row.manifest_key, state="queued")
    approval = row.approval
    check(
        approval["transfer"] is True and approval["submit"] is True and all(lever.gates().values())
    )
    data, upload, policy = review(db, actor, row)
    check(data == approval["snapshot"] and fingerprint(data) == approval["review"])
    # Serialize key rotation or policy revocation with the final attempt decision.
    version = db.scalar(
        sa.select(platform_configuration.c.version)
        .where(platform_configuration.c.domain == DOMAIN)
        .with_for_update(read=True)
    )
    check(version == data["policy"])
    from app.application_worker import owner_for

    current = owner_for(db, row.id)
    check(
        current and current.user_id == actor.user_id and current.workspace_id == actor.workspace_id
    )
    require_platform_submission_capacity(db, row)
    require_approval(row, row.manifest_key, state="queued")
    check(redis.set("jobrovo:lever:post", "1", nx=True, ex=1))
    file = (upload["filename"], base64.b64decode(upload["data"], validate=True), upload["mime"])
    payload = (cipher.decrypt(policy.encrypted_secret), data["fields"], file)
    transition(
        db,
        request,
        actor,
        row,
        "submitting",
        attempted_at=now(),
        detail={"review": approval["review"], "provider": "lever", "transfer": "authorized"},
    )
    return data, payload


def deliver(identifier, request, query, delivery):
    from app import applicant_transport as applicant
    from app.application_worker import owner_for

    data, payload = delivery
    direct = data["contract"] == applicant.DOMAIN
    try:
        reference = (applicant.request if direct else lever.request)(
            data["url"], data["ip"], payload
        )
    except HTTPException:
        reference = None
    with engine.begin() as db:
        actor = owner_for(db, identifier)
        row = db.execute(query.with_for_update()).mappings().one()
        if row.state != "submitting":
            return
        if not reference or not actor:
            transition(
                db,
                request,
                None,
                row,
                "submission_uncertain",
                detail={
                    "reason": "Check the employer confirmation before taking further action.",
                    "transfer": "uncertain",
                },
            )
            return
        finish(
            db,
            request,
            actor,
            row,
            {
                "source": "direct_employer" if direct else "lever_eu",
                "reference": reference,
                "destination": data["url"],
                "confirmed_at": now().isoformat(),
                "artifacts": [data["document"]],
                "transfer": "confirmed",
            },
        )


def material(db, actor, row, source, url):
    fields = {}
    facts = {}
    for name, kind in [("name", "full_name"), ("email", "email")]:
        value, ids = resolve(kind, source, url)
        check(value and value.isprintable())
        fields[name] = value
        facts[name] = ids
    document = artifact(row.manifest, "cv", {"constraints": {"accept": ".pdf,.docx"}})
    check(
        document
        and not any(x in document["filename"] for x in ("/", chr(92), '"'))
        and document["filename"].isprintable()
    )
    upload = stage(db, actor, row.candidate_id, document)
    check(
        base64.b64decode(upload["data"], validate=True).startswith(
            b"%PDF-" if upload["mime"] == "application/pdf" else b"PK\x03\x04"
        )
    )
    return fields, facts, document, upload
