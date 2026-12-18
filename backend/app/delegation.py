"""Candidate delegation is separate from search, onboarding and fixture settings."""

import os
from typing import Literal
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from app import applicant_transport as applicant
from app import assessment_store, private_browser, supervised
from app.agent_policy import effective_agent_policy, get_agent, permits
from app.application_api import transition
from app.application_models import applications
from app.candidate import candidate, candidate_snapshot, configuration, fingerprint, scope, version
from app.candidate_jobs import BudgetError, budget_cost
from app.candidate_schemas import Strict
from app.db import audit, now
from app.form_resolution import evidence, resolve
from app.job_store import record
from app.lever import check
from app.platform_services import save_shared, shared
from app.private_grants import DESTINATION, OFFLINE
from app.resources import read_settings
from app.security import DB, Actor, PlatformAdmin

router = APIRouter()
DOMAIN = "applicant-delegation"
AUTO = "applicant-autopilot"


class Destination(Strict):
    url: str = Field(pattern="^" + applicant.PATTERN + "$")
    employer: str = Field(min_length=1, max_length=150)
    title: str = Field(min_length=1, max_length=150)
    city: str = Field(min_length=1, max_length=100)
    country: Literal["DE"]
    employment: Literal["full-time", "part-time"]
    sha256: str = Field(pattern="^[a-f0-9]{64}$")


class Registry(Strict):
    permission_reference: str = Field(min_length=1, max_length=120)
    destinations: list[Destination] = Field(max_length=20)
    enabled: bool
    supervised: bool
    autonomous: bool


@router.put("/platform/applicant")
def register(body: Registry, request: Request, actor: PlatformAdmin, db: DB):
    check(len({d.url for d in body.destinations}) == len(body.destinations))
    save_shared(db, applicant.DOMAIN, body.model_dump())
    audit(db, request.state.correlation, "applicant.registry", "platform", actor)
    return {"enabled": body.enabled}


@router.get("/platform/applicant")
def registry(actor: PlatformAdmin, db: DB):
    row = shared(db, applicant.DOMAIN)
    return {"policy": row.value if row else None, "gates": applicant.gates()}


def allowed(db, actor):
    row = shared(db, applicant.DOMAIN)
    if (
        row
        and row.value["enabled"]
        and private_browser.enabled()
        and DESTINATION == OFFLINE
        and os.getenv("PRIVATE_BROWSER_DESTINATION") == "display-check"
        and str(actor.user_id) in os.getenv("PRIVATE_BROWSER_USERS", "").split(",")
        and configuration(db, candidate(db, actor), "adaptive-browser")["browser_enabled"]
    ):
        return row


def destination(db, actor, row):
    registry = allowed(db, actor)
    target = row.manifest["destination"]
    check(
        registry
        and target["provider"] == "external"
        and target["source"] == "application_link"
        and row.manifest["method"] == "manual"
        and not row.attempted_at
        and not row.preparation_only
        and not row.manifest.get("supporting")
        and record(db, row.candidate_id, row.job_id).state != "applied"
    )
    applicant.pin(target["url"])
    for item in registry.value["destinations"]:
        if (item["url"], item["title"], item["employer"]) == (
            target["url"],
            row.manifest["title"],
            row.manifest["employer"],
        ):
            return registry, item
    check(False)


class Scope(Strict):
    role: str = Field(min_length=1, max_length=150)
    city: str = Field(min_length=1, max_length=100)
    employment: Literal["full-time", "part-time"]
    minimum: int = Field(ge=1, le=100)
    daily: int = Field(ge=1, le=20)
    pending: int = Field(ge=1, le=100)


class Confirm(Scope):
    review: str
    transfer: bool = Field(strict=True)
    submit: bool = Field(strict=True)


def review_key(db, owner, data):
    current = candidate_snapshot(db, owner, DOMAIN)
    return fingerprint([data, current.version if current else 0])


def basis(db, actor, owner, fields):
    registry = allowed(db, actor)
    agent = get_agent(db, owner)
    check(
        registry
        and registry.value["autonomous"]
        and all(applicant.gates().values())
        and agent
        and agent.policy["mode"] == "supervised"
        and not agent.policy.get("fixture_authorized")
    )
    policy = effective_agent_policy(db, agent.policy)
    check(
        policy.mode == "supervised"
        and fields["daily"] <= policy.submission_limit
        and fields["pending"] <= policy.pending_limit
    )
    matches = [
        d
        for d in registry.value["destinations"]
        if d["title"] == fields["role"]
        and d["city"] == fields["city"]
        and d["employment"] == fields["employment"]
    ]
    check(matches)
    for d in matches:
        applicant.pin(d["url"], True)
    return {
        "scope": fields,
        "registry": registry.version,
        "sites": matches,
        "owner": str(owner),
        "schedule": policy.model_dump(mode="json"),
        "ip": applicant.pin(matches[0]["url"]),
        "constraints": "Germany only · verified work rights and mandatory languages · name, email and approved CV only · no screening answers or extra AI · decisions in JobRovo",
    }


@router.get("/agent/delegation")
def status(actor: Actor, db: DB):
    owner = candidate(db, actor)
    saved = candidate_snapshot(db, owner, DOMAIN)
    registry = allowed(db, actor)
    fields = saved.value.get("scope") if saved else None
    available = bool(registry and registry.value["autonomous"] and all(applicant.gates().values()))
    agent = get_agent(db, owner)
    available = bool(
        available
        and agent
        and agent.policy["mode"] == "supervised"
        and not agent.policy.get("fixture_authorized")
        and effective_agent_policy(db, agent.policy).mode == "supervised"
        and registry.value["destinations"]
    )
    if available:
        try:
            check(not private_browser.call("capacity").get("error"))
            for d in registry.value["destinations"]:
                applicant.pin(d["url"], True)
        except HTTPException:
            available = False
    active = False
    if fields:
        try:
            active = saved.value == basis(db, actor, owner, fields)
        except HTTPException:
            pass
    used = 0
    if active:
        from app.agent_service import first_instant

        a = applications.c
        used = db.scalar(
            sa.select(sa.func.count())
            .select_from(applications)
            .where(
                scope(applications, owner),
                sa.or_(
                    a.attempted_at >= first_instant(effective_agent_policy(db, agent.policy)),
                    a.state.in_(("queued", "preparing", "submitting")),
                ),
            )
        )
    return {
        "used": used,
        "available": available,
        "confirmed": active,
        "version": saved.version if saved else None,
        "scope": fields,
        "destinations": registry.value["destinations"] if available else [],
    }


@router.post("/agent/delegation/review")
def review(body: Scope, actor: Actor, db: DB):
    data = basis(db, actor, candidate(db, actor), body.model_dump())
    check(not private_browser.call("capacity").get("error"))
    return {"review": review_key(db, UUID(data["owner"]), data), **data}


def revoke(db, owner, actor, request):
    current = candidate_snapshot(db, owner, DOMAIN)
    if not current or not current.value:
        return
    version(db, owner, DOMAIN, {})
    for row in db.execute(
        sa.select(applications)
        .where(
            scope(applications, owner),
            applications.c.state == "queued",
            applications.c.approval["source"].as_string() == AUTO,
        )
        .with_for_update()
    ).mappings():
        transition(
            db,
            request,
            actor,
            row,
            "prepared",
            approval=None,
            detail={"reason": "Delegation revoked"},
        )
    audit(db, request.state.correlation, "delegation.revoked", "candidate", actor, owner)


@router.delete("/agent/delegation")
def remove(request: Request, actor: Actor, db: DB):
    revoke(db, candidate(db, actor, lock=True), actor, request)
    return {"confirmed": False}


@router.put("/agent/delegation")
def confirm(body: Confirm, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    data = basis(db, actor, owner, body.model_dump(include=set(Scope.model_fields)))
    check(body.transfer and body.submit and review_key(db, owner, data) == body.review)
    check(not private_browser.call("capacity").get("error"))
    revoke(db, owner, actor, request)
    revision = version(db, owner, DOMAIN, data)
    audit(db, request.state.correlation, "delegation.confirmed", "candidate", actor, owner)
    return {"confirmed": True, "version": revision}


def evaluate(db, actor, row):
    from app.agent_service import FINAL, first_instant

    owner = row.candidate_id
    saved = candidate_snapshot(db, owner, DOMAIN)
    check(
        saved
        and saved.value
        and permits(db, owner, "submission")
        and read_settings(db, actor).execution_enabled
    )
    fields = saved.value["scope"]
    check(saved.value == basis(db, actor, owner, fields))
    _, site = destination(db, actor, row)
    check(site in saved.value["sites"])
    if resolve("authorization", evidence(db, owner), site["url"])[0] != "Yes":
        raise HTTPException(409, "Verify unrestricted German work authorization")
    assessment = assessment_store.view(db, owner, record(db, owner, row.job_id))
    check(assessment["current"] and assessment["state"] == "qualified")
    result = assessment["decision"]["result"]
    check(
        result["score"] >= fields["minimum"]
        and result["language"]["status"] == "pass"
        and result["professional_gate"] == "pass"
    )
    budget = configuration(db, owner, "ai-budgets")
    try:
        budget_cost(
            db,
            owner,
            {**budget, "pricing": {"no-model": {"input_per_million": 0, "output_per_million": 0}}},
            "no-model",
            0,
            0,
        )
    except BudgetError:
        raise HTTPException(409, "AI allowance exhausted") from None
    policy = effective_agent_policy(db, get_agent(db, owner).policy)
    a = applications.c
    used, pending = db.execute(
        sa.select(
            sa.func.count().filter(
                sa.or_(
                    a.attempted_at >= first_instant(policy),
                    a.state.in_(("queued", "preparing", "submitting")),
                )
            ),
            sa.func.count().filter(a.state.not_in(FINAL)),
        ).where(scope(applications, owner), a.id != row.id)
    ).one()
    if used >= fields["daily"] or pending >= fields["pending"]:
        raise HTTPException(409, "Delegation workload limit reached")
    return saved.version


def method(db, actor, row):
    if row.attempted_at or row.state != "prepared":
        return "blocked"
    try:
        supervised.permitted(db, actor, row)
        return "provider-api"
    except HTTPException:
        pass
    try:
        registry, _ = destination(db, actor, row)
    except HTTPException:
        return "manual"
    if db.scalar(
        sa.select(supervised.application_events.c.id).where(
            supervised.application_events.c.application_id == row.id,
            supervised.application_events.c.event == "applicant_intervention",
        )
    ):
        return "manual"
    try:
        evaluate(db, actor, row)
        return AUTO
    except HTTPException:
        return "applicant-supervised" if registry.value["supervised"] else "manual"


@router.get("/application-executions/{identifier}/method")
def selected(identifier: UUID, actor: Actor, db: DB):
    return {"method": method(db, actor, supervised.owned_application(db, actor, identifier))}


def prepare(db, actor, row, automatic):
    from app.db import redis

    registry, site = destination(db, actor, row)
    agent = get_agent(db, row.candidate_id)
    check((not agent or agent.state == "active") and read_settings(db, actor).execution_enabled)
    check(automatic or registry.value["supervised"])
    revision = evaluate(db, actor, row) if automatic else None
    source, inputs = supervised.validate(db, actor, row)
    url = site["url"]
    ip = applicant.pin(url)
    fields, facts, document, upload = supervised.material(db, actor, row, source, url)
    flags = applicant.gates()
    if private_browser.call("capacity")["active"]:
        raise HTTPException(423, "Browser busy")
    if not redis.set("jobrovo:direct:get", "1", nx=True, ex=1):
        raise HTTPException(423, "Wait for the employer request limit")
    html, digest = applicant.request(url, ip)
    if digest != site["sha256"]:
        raise HTTPException(422, "The employer form changed")
    result = private_browser.call(
        "applicant",
        {
            "candidate": str(row.candidate_id),
            "workspace": str(actor.workspace_id),
            "login": str(row.id),
            "destination": OFFLINE,
        },
        payload={"url": url, "html": html, "fields": fields, "upload": upload},
    )
    check(result.get("ready"))
    return {
        "contract": applicant.DOMAIN,
        "url": url,
        "ip": ip,
        "site": site,
        "registry": registry.version,
        "delegation": revision,
        "fields": fields,
        "facts": facts,
        "manifest": row.manifest_key,
        "inputs": inputs,
        "document": document,
        "application": str(row.id),
        "candidate": str(row.candidate_id),
        "user": str(actor.user_id),
        "workspace": str(actor.workspace_id),
        "job": str(row.job_id),
        "shape": result["shape"],
        "gates": flags,
    }, upload


ROOT = "/application-executions/{identifier}/applicant"


@router.get(ROOT)
def available(identifier: UUID, actor: Actor, db: DB):
    row = supervised.owned_application(db, actor, identifier)
    info = intervention(db, actor, row) if row.state == "prepared" else {}
    return {"available": info.get("method") == "applicant-supervised", **info}


@router.post(ROOT + "/review")
def inspect(identifier: UUID, actor: Actor, db: DB):
    row = supervised.owned_application(db, actor, identifier, lock=True)
    check(row.state == "prepared")
    data, _ = prepare(db, actor, row, False)
    digest = fingerprint(data)
    db.execute(
        supervised.application_events.insert().values(
            application_id=row.id,
            candidate_id=row.candidate_id,
            event="applicant_review",
            details={"review": digest},
        )
    )
    return {
        "review": digest,
        "fields": data["fields"],
        "document": data["document"],
        "enabled": data["gates"]["transfer"] and data["gates"]["submit"],
    }


def enqueue(db, actor, row, request, data):
    applicant.pin(data["url"], True)
    supervised.require_platform_submission_capacity(db, row, include_queued=True)
    instant = now()
    transition(
        db,
        request,
        actor,
        row,
        "queued",
        queued_at=instant,
        approval={
            "manifest_key": row.manifest_key,
            "user_id": str(actor.user_id),
            "approved_at": instant.isoformat(),
            "expires_at": (instant + supervised.APPROVAL_TTL).isoformat(),
            "review": fingerprint(data),
            "snapshot": data,
            "source": AUTO if data["delegation"] else "applicant-supervised",
            "transfer": True,
            "submit": True,
        },
    )


@router.post(ROOT + "/submit", status_code=202)
def authorize(identifier: UUID, body: supervised.Approval, request: Request, actor: Actor, db: DB):
    row = supervised.owned_application(db, actor, identifier, lock=True)
    events = supervised.application_events.c
    check(
        row.state == "prepared"
        and body.transfer
        and body.submit
        and db.scalar(
            sa.select(events.id).where(
                events.application_id == row.id,
                events.event == "applicant_review",
                events.details["review"].as_string() == body.review,
                events.created_at > now() - supervised.APPROVAL_TTL,
            )
        )
    )
    data, _ = prepare(db, actor, row, False)
    check(body.review == fingerprint(data))
    enqueue(db, actor, row, request, data)
    return {"state": "queued"}


def advance_direct(db, actor, row, request):
    from app.agent_service import reserve, seen

    if method(db, actor, row) != AUTO or seen(
        db, row.candidate_id, row.job_id, "submission", row.manifest_key
    ):
        return False
    events = supervised.application_events
    try:
        data, _ = prepare(db, actor, row, True)
    except HTTPException as error:
        if error.status_code != 423:
            db.execute(
                events.insert().values(
                    application_id=row.id,
                    candidate_id=row.candidate_id,
                    event="applicant_intervention",
                    details={
                        "reason": "Review employer requirements or apply manually",
                        "code": "requirements_changed"
                        if error.status_code == 422
                        else "preflight_unavailable",
                    },
                )
            )
        return False
    enqueue(db, actor, row, request, data)
    reserve(db, row.candidate_id, row.job_id, "submission", row.manifest_key, application_id=row.id)
    return True


def claim(db, actor, row, request):
    import base64

    from app.db import redis
    from app.models import platform_configuration

    approval = row.approval
    supervised.require_approval(row, row.manifest_key, state="queued")
    check(
        approval["user_id"] == str(actor.user_id)
        and approval["transfer"] is True
        and approval["submit"] is True
    )
    auto = approval["source"] == AUTO
    data, upload = prepare(db, actor, row, auto)
    check(approval["review"] == fingerprint(data) and data == approval["snapshot"])
    check(
        db.scalar(
            sa.select(platform_configuration.c.version)
            .where(platform_configuration.c.domain == applicant.DOMAIN)
            .with_for_update(read=True)
        )
        == data["registry"]
    )
    from app.application_worker import owner_for

    current = owner_for(db, row.id)
    check(
        current and current.user_id == actor.user_id and current.workspace_id == actor.workspace_id
    )
    if auto:
        check(evaluate(db, actor, row) == data["delegation"])
    supervised.require_platform_submission_capacity(db, row)
    supervised.require_approval(row, row.manifest_key, state="queued")
    applicant.pin(data["url"], True)
    if not redis.set("jobrovo:direct:post", "1", nx=True, ex=15):
        raise HTTPException(423, "Employer rate limit")
    file = (upload["filename"], base64.b64decode(upload["data"], validate=True), upload["mime"])
    transition(
        db,
        request,
        actor,
        row,
        "submitting",
        attempted_at=now(),
        detail={"review": approval["review"], "delegation": data["delegation"]},
    )
    return data, (data["fields"], file)


def intervention(db, actor, row):
    code, reason = "manual_handoff", "This portal requires a manual application"
    method_name = method(db, actor, row)
    if method_name == AUTO:
        code, reason = "pending_check", "Waiting for browser capacity and final checks"
    elif method_name == "applicant-supervised":
        code, reason = (
            "individual_approval",
            "Review your details and authorize transfer and submission",
        )
        saved = candidate_snapshot(db, row.candidate_id, DOMAIN)
        if saved and saved.value:
            try:
                evaluate(db, actor, row)
            except HTTPException as exc:
                codes = {
                    "Delegation workload limit reached": "workload_limit",
                    "AI allowance exhausted": "budget",
                    "Verify unrestricted German work authorization": "work_authorization",
                }
                if exc.detail in codes:
                    code, reason = codes[exc.detail], exc.detail
    else:
        events = supervised.application_events.c
        failure = db.scalar(
            sa.select(events.details).where(
                events.application_id == row.id, events.event == "applicant_intervention"
            )
        )
        if failure:
            code, reason = failure["code"], failure["reason"]
    return {"code": code, "reason": reason, "method": method_name}


def choose(db, actor, owner, job, choices):
    from types import SimpleNamespace

    # Rank only existing canonical links. Full checks still run on the immutable package.
    direct = None
    for target in choices:
        if target["provider"] not in {"lever", "external"}:
            continue
        row = SimpleNamespace(
            candidate_id=owner,
            job_id=job.id,
            attempted_at=None,
            preparation_only=False,
            manifest={
                "method": "manual",
                "employer": job.details.get("employer"),
                "title": job.details.get("title"),
                "destination": target,
            },
        )
        try:
            if target["provider"] == "lever":
                supervised.permitted(db, actor, row)
                return target
            registry, _ = destination(db, actor, row)
            if registry.value["supervised"] or registry.value["autonomous"]:
                direct = direct or target
        except HTTPException:
            continue
    return direct or choices[0]
