"""Approval and submission boundary for candidate-owned application executions."""

from datetime import timedelta
from typing import Literal
from uuid import UUID

import httpx
import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy.dialects.postgresql import insert

from app.application_adapters import ADAPTERS, sent_files
from app.application_models import application_events, applications, browser_sessions
from app.application_rules import (
    PROVIDERS,
    application_manifest,
    destination_key,
    destinations_for,
    normalize_destination,
)
from app.candidate import candidate, configuration, fingerprint, scope
from app.candidate_schemas import Strict
from app.db import audit, config, engine, now
from app.document_api import handoff
from app.document_store import owned_row
from app.job_models import vacancies
from app.job_store import event, record
from app.resources import read_settings
from app.security import DB, Actor, rate_limit

router = APIRouter()
PreparationMethod = Literal["manual", "fixture_api", "fixture_playwright", "fixture_adaptive"]
APPROVAL_TTL = timedelta(minutes=30)
UNCERTAIN_AFTER = timedelta(minutes=3)


class Preparation(Strict):
    package_id: UUID
    destination: str = Field(max_length=2000)
    method: PreparationMethod = "manual"
    answer: bool | None = None


class Authorization(Strict):
    manifest_key: str = Field(pattern=r"^[a-f0-9]{64}$")
    authorize: Literal[True]


class ScreeningAnswer(Strict):
    answer: bool


class Confirmation(Strict):
    submitted: bool
    reference: str = Field(default="", max_length=160)


def transition(db, request, actor, row, state, *, detail=None, **values):
    db.execute(
        applications.update().where(applications.c.id == row.id).values(state=state, **values)
    )
    db.execute(
        application_events.insert().values(
            candidate_id=row.candidate_id,
            application_id=row.id,
            event=state,
            details=detail or {},
        )
    )
    audit(db, request.state.correlation, f"application.{state}", "application", actor, row.id)


def owned_application(db, actor, identifier, lock=False):
    owner = candidate(db, actor, lock=lock)
    return owned_row(db, applications, owner, identifier, "Application execution")


def effective_state(row):
    if row.state == "submitting" and now() - row.attempted_at >= UNCERTAIN_AFTER:
        return "submission_uncertain"
    return row.state


def view(row):
    approval = row.approval
    return {
        **dict(row),
        "state": effective_state(row),
        "authorization_current": bool(
            approval and row.state == "approved" and approval["expires_at"] > now().isoformat()
        ),
    }


def current_manifest(db, actor, row, answer=None):
    if answer is None:
        recorded = row.manifest.get("screening", {}).get("answer") or {}
        if recorded.get("source") == "candidate":
            answer = recorded["value"]
    return application_manifest(
        db,
        actor,
        row.package_id,
        row.job_id,
        row.manifest["destination"]["url"],
        row.manifest["method"],
        config.application_fixture_enabled,
        answer,
    )


def verify_current(db, actor, row):
    current = current_manifest(db, actor, row)
    if fingerprint(current) != row.manifest_key:
        raise HTTPException(
            409, "Application inputs changed. Cancel and prepare a fresh execution."
        )
    if "screening" in current and current["screening"]["answer"] is None:
        raise HTTPException(409, "Answer the open screening question")
    return current


def require_approval(row, supplied, *, state="approved"):
    if row.state != state or not row.approval:
        raise HTTPException(409, "Authorize the application manifest before starting submission")
    if (
        row.approval["expires_at"] <= now().isoformat()
        or row.approval["manifest_key"] != row.manifest_key
        or supplied != row.manifest_key
    ):
        raise HTTPException(409, "Application approval expired or the reviewed manifest changed")


def finish(db, request, actor, row, receipt):
    job = record(db, row.candidate_id, row.job_id)
    db.execute(
        vacancies.update()
        .where(vacancies.c.id == row.job_id)
        .values(
            state="applied",
            decision={
                **job.decision,
                "application": {
                    "applied_on": now().date().isoformat(),
                    "outcome": "submitted",
                    "execution_id": str(row.id),
                    "confirmation_source": receipt["source"],
                },
            },
        )
    )
    transition(db, request, actor, row, "submitted", receipt=receipt, finished_at=now())
    event(
        db, row.candidate_id, row.job_id, "application_submitted", {"application_id": str(row.id)}
    )


@router.get("/application-providers")
def providers(actor: Actor):
    rows = [
        {"provider": provider, "methods": ["manual"], "automation_authorized": False}
        for provider in [*PROVIDERS, "external"]
    ]
    if config.application_fixture_enabled:
        rows.append(
            {"provider": "fixture", "methods": list(ADAPTERS), "automation_authorized": True}
        )
    return rows


@router.get("/application-packages/{package_id}/destinations")
def available_destinations(package_id: UUID, actor: Actor, db: DB):
    return destinations_for(handoff(package_id, actor, db), config.application_fixture_enabled)


@router.post("/jobs/{job_id}/applications/prepare", status_code=201)
def prepare(job_id: UUID, data: Preparation, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    job = record(db, owner, job_id)
    if job.state == "applied":
        raise HTTPException(409, "This vacancy already has an application")
    destination = normalize_destination(data.destination)
    manifest = application_manifest(
        db,
        actor,
        data.package_id,
        job_id,
        destination,
        data.method,
        config.application_fixture_enabled,
        data.answer,
    )
    key = fingerprint(manifest)
    initial = (
        "needs_input" if manifest.get("screening", {}).get("answer", True) is None else "prepared"
    )
    prior = (
        db.execute(
            sa.select(applications).where(
                scope(applications, owner),
                applications.c.job_id == job_id,
                applications.c.state != "cancelled",
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        prior
        and prior.state in {"needs_input", "prepared", "approved"}
        and prior.manifest_key == key
    ):
        return view(prior)
    row = (
        db.execute(
            insert(applications)
            .values(
                candidate_id=owner,
                job_id=job_id,
                package_id=data.package_id,
                destination_key=destination_key(destination, job_id),
                manifest_key=key,
                state=initial,
                manifest=manifest,
            )
            .on_conflict_do_nothing()
            .returning(applications)
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(409, "An application already exists for this vacancy or destination")
    transition(db, request, actor, row, initial)
    return view(row)


@router.get("/application-executions")
def list_applications(
    actor: Actor, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    rows = db.execute(
        sa.select(applications)
        .where(scope(applications, candidate(db, actor)))
        .order_by(applications.c.created_at.desc(), applications.c.id.desc())
        .limit(limit)
        .offset(offset)
    ).mappings()
    return [view(row) for row in rows]


@router.get("/application-executions/{identifier}")
def details(identifier: UUID, actor: Actor, db: DB):
    return view(owned_application(db, actor, identifier))


@router.get("/application-executions/{identifier}/handoff")
def orchestration_handoff(identifier: UUID, actor: Actor, db: DB):
    row = owned_application(db, actor, identifier)
    status = effective_state(row)
    blockers = []
    if status in {"needs_input", "prepared", "approved"}:
        try:
            verify_current(db, actor, row)
        except HTTPException as error:
            blockers.append(str(error.detail))
    return {
        "execution_id": row.id,
        "job_id": row.job_id,
        "package_id": row.package_id,
        "state": status,
        "method": row.manifest["method"],
        "manifest_key": row.manifest_key,
        "approval_current": not blockers and view(row)["authorization_current"],
        "blockers": blockers,
        "candidate_action_required": status
        in {"needs_input", "prepared", "manual_handoff", "submission_uncertain", "auth_required"},
        "confirmation_source": row.receipt["source"] if row.receipt else None,
    }


@router.get("/application-executions/{identifier}/events")
def history(identifier: UUID, actor: Actor, db: DB):
    row = owned_application(db, actor, identifier)
    return [
        dict(item)
        for item in db.execute(
            sa.select(application_events)
            .where(
                scope(application_events, row.candidate_id),
                application_events.c.application_id == row.id,
            )
            .order_by(application_events.c.created_at, application_events.c.id)
        ).mappings()
    ]


@router.post("/application-executions/{identifier}/answer")
def answer_question(
    identifier: UUID, data: ScreeningAnswer, request: Request, actor: Actor, db: DB
):
    row = owned_application(db, actor, identifier, lock=True)
    if row.state not in {"needs_input", "prepared", "approved"} or "screening" not in row.manifest:
        raise HTTPException(409, "This application cannot accept a screening answer")
    current = current_manifest(db, actor, row, data.answer)
    transition(
        db,
        request,
        actor,
        row,
        "prepared",
        manifest=current,
        manifest_key=fingerprint(current),
        approval=None,
        detail={"screening_answer_revised": True},
    )
    return view(owned_application(db, actor, identifier))


@router.post("/application-executions/{identifier}/validate")
def validate(identifier: UUID, actor: Actor, db: DB):
    row = owned_application(db, actor, identifier)
    verify_current(db, actor, row)
    return {"valid": True, "manifest_key": row.manifest_key}


@router.post("/application-executions/{identifier}/approve")
def approve(identifier: UUID, data: Authorization, request: Request, actor: Actor, db: DB):
    row = owned_application(db, actor, identifier, lock=True)
    if row.manifest["destination"]["provider"] == "synthetic":
        raise HTTPException(409, "Controlled form checks cannot be submitted")
    if row.state not in {"prepared", "approved"} or row.manifest_key != data.manifest_key:
        raise HTTPException(409, "Review the current application manifest before authorizing")
    verify_current(db, actor, row)
    instant = now()
    transition(
        db,
        request,
        actor,
        row,
        "approved",
        approval={
            "manifest_key": row.manifest_key,
            "user_id": str(actor.user_id),
            "approved_at": instant.isoformat(),
            "expires_at": (instant + APPROVAL_TTL).isoformat(),
        },
    )
    return view(owned_application(db, actor, identifier))


@router.post("/application-executions/{identifier}/cancel")
def cancel(identifier: UUID, request: Request, actor: Actor, db: DB):
    row = owned_application(db, actor, identifier, lock=True)
    if row.state not in {
        "needs_input",
        "prepared",
        "approved",
        "queued",
        "preparing",
        "paused",
        "blocked",
        "auth_required",
    }:
        raise HTTPException(409, "Only executions that have not started can be cancelled")
    transition(db, request, actor, row, "cancelled", finished_at=now())
    return {"state": "cancelled"}


def require_platform_submission_capacity(db, row, *, include_queued=False):
    from app.agent_policy import policy_limits

    db.execute(
        sa.select(
            sa.func.pg_advisory_xact_lock(
                913781034,
                sa.func.hashtext(str(row.candidate_id)),
            )
        )
    )
    day = now().replace(hour=0, minute=0, second=0, microsecond=0)
    counted = applications.c.attempted_at >= day
    if include_queued:
        counted = sa.or_(
            counted,
            sa.and_(
                applications.c.state.in_(("queued", "preparing")),
                applications.c.preparation_only.is_(False),
            ),
        )
    used = db.scalar(
        sa.select(sa.func.count())
        .select_from(applications)
        .where(
            scope(applications, row.candidate_id),
            applications.c.id != row.id,
            sa.or_(
                applications.c.manifest["method"].as_string() != "manual",
                applications.c.approval["source"]
                .as_string()
                .in_(("lever-supervised", "applicant-autopilot", "applicant-supervised")),
            ),
            counted,
        )
    )
    if used >= policy_limits(db)["daily_applications"]:
        raise HTTPException(409, "The platform daily application limit has been reached")


@router.post("/application-executions/{identifier}/submit")
def submit(identifier: UUID, data: Authorization, request: Request, actor: Actor):
    rate_limit(f"application-submit:{actor.user_id}", 20, 3600)
    with engine.begin() as db:
        row = owned_application(db, actor, identifier, lock=True)
        if (
            row.state == "queued"
            and not row.preparation_only
            and row.manifest_key == data.manifest_key
        ):
            return JSONResponse({"state": "queued", "id": str(identifier)}, status_code=202)
        require_approval(row, data.manifest_key)
        manifest = verify_current(db, actor, row)
        method = manifest["method"]
        if method == "manual":
            transition(db, request, actor, row, "manual_handoff", attempted_at=now())
            return {"state": "manual_handoff", "destination": manifest["destination"]["url"]}
        validate_execution_method(db, actor, row)
        require_platform_submission_capacity(db, row, include_queued=True)
        from app.agent_policy import effective_agent_policy, get_agent, managed_application, permits
        from app.agent_service import remaining, reserve

        if managed_application(db, row.id):
            if not permits(db, row.candidate_id, "submission"):
                raise HTTPException(409, "Resume JobRovo during operating hours before submitting")
            policy = effective_agent_policy(db, get_agent(db, row.candidate_id).policy)
            if not remaining(db, row.candidate_id, policy, "submission"):
                raise HTTPException(409, "The daily application submission limit has been reached")
            reserve(
                db,
                row.candidate_id,
                row.job_id,
                "submission",
                row.manifest_key,
                application_id=row.id,
            )
        transition(db, request, actor, row, "queued", queued_at=now(), preparation_only=False)
    from app.application_worker import publish

    publish(identifier)
    return JSONResponse({"state": "queued", "id": str(identifier)}, status_code=202)


@router.post("/application-executions/{identifier}/prepare-browser", status_code=202)
def queue_browser_preparation(identifier: UUID, request: Request, actor: Actor):
    with engine.begin() as db:
        row = owned_application(db, actor, identifier, lock=True)
        if row.state not in {"prepared", "approved", "paused"} or row.manifest["method"] not in {
            "fixture_playwright",
            "fixture_adaptive",
        }:
            raise HTTPException(409, "Browser preparation is unavailable for this execution")
        verify_current(db, actor, row)
        validate_execution_method(db, actor, row)
        transition(
            db,
            request,
            actor,
            row,
            "queued",
            queued_at=now(),
            approval=None,
            preparation_only=True,
            browser_prepared_key=None,
        )
    from app.application_worker import publish

    publish(identifier)
    return {"state": "queued", "id": identifier}


def validate_execution_method(db, actor, row):
    browser = configuration(db, row.candidate_id, "adaptive-browser")
    if row.manifest["method"] in {"fixture_playwright", "fixture_adaptive"} and not browser.get(
        "browser_enabled", True
    ):
        raise HTTPException(409, "Candidate browser execution is disabled")
    if row.manifest["method"] == "fixture_adaptive" and browser["model_mode"] == "disabled":
        raise HTTPException(409, "Adaptive browser preparation is disabled")
    if not read_settings(db, actor).execution_enabled:
        raise HTTPException(409, "Workspace execution is paused")
    if not config.application_fixture_enabled or row.manifest["method"] not in ADAPTERS:
        raise HTTPException(409, "The selected execution method is unavailable")
    if db.scalar(
        sa.select(
            sa.exists().where(
                browser_sessions.c.application_id == row.id,
                browser_sessions.c.state.in_(("observing", "paused", "takeover")),
                browser_sessions.c.expires_at > now(),
            )
        )
    ):
        raise HTTPException(409, "Stop the review browser before controlled submission")


@router.post("/application-executions/{identifier}/reconcile")
def reconcile(identifier: UUID, request: Request, actor: Actor):
    rate_limit(f"application-reconcile:{actor.user_id}", 30, 3600)
    with engine.connect() as db:
        row = owned_application(db, actor, identifier)
        method = row.manifest["method"]
        adapter = ADAPTERS.get(method)
        if (
            effective_state(row) != "submission_uncertain"
            or not config.application_fixture_enabled
            or not adapter
        ):
            raise HTTPException(409, "This execution has no provider confirmation to check")
        manifest = row.manifest
    try:
        confirmation = adapter.lookup(identifier, manifest)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        confirmation = None
    if not confirmation:
        return {"state": "submission_uncertain"}
    with engine.begin() as db:
        row = owned_application(db, actor, identifier, lock=True)
        if effective_state(row) != "submission_uncertain":
            raise HTTPException(409, "The execution was already reconciled")
        receipt = {"source": method, "reference": confirmation, "artifacts": sent_files(manifest)}
        finish(db, request, actor, row, receipt)
    return {"state": "submitted", "receipt": receipt}


@router.post("/application-executions/{identifier}/resolve")
def resolve(identifier: UUID, data: Confirmation, request: Request, actor: Actor, db: DB):
    row = owned_application(db, actor, identifier, lock=True)
    state = effective_state(row)
    if state not in {"manual_handoff", "submission_uncertain"}:
        raise HTTPException(409, "This execution does not need confirmation")
    if state == "submission_uncertain" and (not data.submitted or not data.reference.strip()):
        raise HTTPException(
            409, "An uncertain transmission requires independent confirmation evidence"
        )
    if not data.submitted:
        transition(
            db,
            request,
            actor,
            row,
            "cancelled",
            finished_at=now(),
            detail={"candidate_attested_no_submission": True},
        )
        return {"state": "cancelled"}
    receipt = {"source": "candidate_attested", "reference": data.reference.strip()}
    finish(db, request, actor, row, receipt)
    return {"state": "submitted", "receipt": receipt}
