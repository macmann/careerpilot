"""Durable application dispatch. Redelivery never repeats an irreversible attempt."""

from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import HTTPException
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from app.adaptive_model import model_access
from app.application_adapters import (
    ADAPTERS,
    FixtureAuthenticationRequired,
    approved_uploads,
    prepare_adaptive,
    sent_files,
)
from app.application_api import (
    UNCERTAIN_AFTER,
    finish,
    require_approval,
    require_platform_submission_capacity,
    transition,
    validate_execution_method,
    verify_current,
)
from app.application_models import applications, browser_sessions
from app.candidate import configuration
from app.db import engine, now, redis
from app.models import memberships, profiles, users, workspaces
from app.operations import app


def publish(identifier):
    try:
        # Keep the durable outbox from flooding the broker while a worker is busy.
        if not redis.set(f"careerpilot:application-dispatch:{identifier}", "1", nx=True, ex=45):
            return False
        execute.apply_async(args=[str(identifier)], queue="application_execution", retry=False)
    except (OperationalError, RedisError, OSError):
        # The scheduler will find the committed queued row.
        return False
    return True


def outbox():
    request = SimpleNamespace(state=SimpleNamespace(correlation=uuid4()))
    with engine.begin() as db:
        stalled = (
            db.execute(
                sa.select(applications)
                .where(
                    applications.c.state == "submitting",
                    applications.c.attempted_at <= now() - UNCERTAIN_AFTER,
                )
                .limit(30)
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .all()
        )
        for row in stalled:
            transition(
                db,
                request,
                None,
                row,
                "submission_uncertain",
                detail={"reason": "The submission worker did not record an outcome"},
            )
        interrupted = (
            db.execute(
                sa.select(applications)
                .where(
                    applications.c.state == "preparing",
                    applications.c.queued_at <= now() - UNCERTAIN_AFTER,
                )
                .limit(30)
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .all()
        )
        for row in interrupted:
            db.execute(
                browser_sessions.update()
                .where(
                    browser_sessions.c.application_id == row.id,
                    browser_sessions.c.state.in_(("running", "headless", "pause_requested")),
                )
                .values(state="expired", expires_at=now())
            )
            transition(
                db,
                request,
                None,
                row,
                "queued" if row.preparation_only else "blocked",
                queued_at=now(),
                detail={"reason": "The browser worker stopped before submission"},
            )
        identifiers = db.scalars(
            sa.select(applications.c.id)
            .where(
                applications.c.state == "queued",
            )
            .order_by(applications.c.queued_at, applications.c.id)
            .limit(30)
        ).all()
    for identifier in identifiers:
        publish(identifier)


def owner_for(db, identifier):
    return (
        db.execute(
            sa.select(
                profiles.c.workspace_id,
                profiles.c.owner_user_id.label("user_id"),
                profiles.c.id.label("candidate_id"),
            )
            .join(applications, applications.c.candidate_id == profiles.c.id)
            .join(users, users.c.id == profiles.c.owner_user_id)
            .join(workspaces, workspaces.c.id == profiles.c.workspace_id)
            .join(
                memberships,
                sa.and_(
                    memberships.c.workspace_id == profiles.c.workspace_id,
                    memberships.c.user_id == profiles.c.owner_user_id,
                ),
            )
            .where(
                applications.c.id == identifier,
                profiles.c.status == "active",
                users.c.status == "active",
                users.c.must_change_password.is_(False),
                workspaces.c.status == "active",
            )
            .with_for_update(of=profiles)
        )
        .mappings()
        .one_or_none()
    )


def agent_permits(db, row):
    from app.agent_policy import effective_agent_policy, get_agent, managed_application, permits

    if not managed_application(db, row.id):
        return True
    stage = "application" if row.preparation_only else "submission"
    if not permits(db, row.candidate_id, stage):
        return False
    if row.approval and row.approval.get("source") == "agent_fixture":
        policy = effective_agent_policy(db, get_agent(db, row.candidate_id).policy)
        return (
            policy.mode == "authorized"
            and policy.fixture_authorized
            and policy.fixture_interview_available is not None
            and policy.fixture_interview_available == row.manifest["screening"]["answer"]["value"]
        )
    return True


@app.task(name="careerpilot.application_execute", time_limit=90, soft_time_limit=75)
def execute(identifier):
    identifier = UUID(identifier)
    request = SimpleNamespace(state=SimpleNamespace(correlation=uuid4()))
    query = sa.select(applications).where(applications.c.id == identifier)
    with engine.begin() as db:
        actor = owner_for(db, identifier)
        row = db.execute(query.with_for_update()).mappings().one_or_none()
        if not row or row.state != "queued":
            return
        if not actor:
            transition(
                db, request, None, row, "blocked", detail={"reason": "The candidate is inactive"}
            )
            return
        if not agent_permits(db, row):
            return
        if (row.approval or {}).get("source") in {"applicant-supervised", "applicant-autopilot"}:
            from app.delegation import claim as direct_claim
            from app.supervised import deliver

            try:
                delivery = direct_claim(db, actor, row, request)
            except HTTPException as error:
                if error.status_code == 423:
                    return
                transition(
                    db,
                    request,
                    actor,
                    row,
                    "blocked",
                    approval=None,
                    detail={
                        "reason": "Review the current form, eligibility and delegation before proceeding."
                    },
                )
                return
            db.commit()
            return deliver(identifier, request, query, delivery)
        if (row.approval or {}).get("source") == "lever-supervised":
            from app.supervised import claim, deliver

            try:
                delivery = claim(db, actor, row, request)
            except HTTPException:
                transition(
                    db,
                    request,
                    actor,
                    row,
                    "blocked",
                    approval=None,
                    detail={
                        "reason": "The approved Lever plan is no longer available. Review before retrying."
                    },
                )
                return
            db.commit()
            return deliver(identifier, request, query, delivery)
        try:
            if not row.preparation_only:
                require_approval(row, row.manifest_key, state="queued")
                require_platform_submission_capacity(db, row)
                if row.approval["user_id"] != str(actor.user_id):
                    raise HTTPException(409, "The candidate owner changed after approval")
            manifest = verify_current(db, actor, row)
            validate_execution_method(db, actor, row)
            policy = configuration(db, row.candidate_id, "adaptive-browser")
            if urlsplit(manifest["destination"]["url"]).path.startswith("/jobs/auth-"):
                profile = db.scalar(
                    sa.select(
                        sa.func.coalesce(browser_sessions.c.profile_id, browser_sessions.c.id)
                    )
                    .where(
                        browser_sessions.c.candidate_id == row.candidate_id,
                        browser_sessions.c.application_id == row.id,
                        browser_sessions.c.state.in_(("stopped", "expired")),
                        browser_sessions.c.authenticated_at > now() - timedelta(minutes=45),
                    )
                    .order_by(browser_sessions.c.authenticated_at.desc())
                    .limit(1)
                )
                if not profile:
                    request_authentication(db, request, actor, row)
                    return
                from app.browser_api import profile_source

                manifest["_fixture_profile"] = str(profile_source(db, row.candidate_id, profile))
            elif manifest["method"] == "fixture_playwright" and policy.get("default_profile_id"):
                from app.browser_api import profile_source

                manifest["_fixture_profile"] = str(
                    profile_source(db, row.candidate_id, UUID(policy["default_profile_id"]))
                )
            uploads = approved_uploads(db, actor, manifest)
        except HTTPException as error:
            transition(db, request, actor, row, "blocked", detail={"reason": str(error.detail)})
            return
        method = manifest["method"]
        adapter = ADAPTERS[method]
        prepare = row.preparation_only or (
            row.browser_prepared_key != row.manifest_key
            and (
                method == "fixture_adaptive"
                or (method == "fixture_playwright" and hasattr(adapter, "prepare"))
            )
        )
        if prepare:
            lease_end = now() + timedelta(seconds=policy.get("max_session_seconds", 600))
            intervention_timeout = policy.get("intervention_timeout_seconds", 600)
            session_id = db.scalar(
                browser_sessions.insert()
                .values(
                    candidate_id=row.candidate_id,
                    application_id=row.id,
                    state="running" if policy.get("headed", True) else "headless",
                    expires_at=lease_end,
                )
                .returning(browser_sessions.c.id)
            )
            transition(db, request, actor, row, "preparing", queued_at=now())
        else:
            transition(db, request, actor, row, "submitting", attempted_at=now())

    if prepare:
        profile = manifest.get("_fixture_profile")
        result = prepare_browser(actor, manifest, identifier, uploads, session_id, policy)
        with engine.begin() as db:
            actor = owner_for(db, identifier)
            row = db.execute(query.with_for_update()).mappings().one()
            status = result["state"]
            held = row.state == "preparing" and status in {"paused", "takeover"}
            db.execute(
                browser_sessions.update()
                .where(browser_sessions.c.id == session_id)
                .values(
                    state=status if held else "stopped",
                    expires_at=min(lease_end, now() + timedelta(seconds=intervention_timeout))
                    if held
                    else now(),
                )
            )
            if row.state != "preparing":
                return
            if held:
                transition(
                    db,
                    request,
                    actor,
                    row,
                    "paused",
                    approval=None,
                    detail={"reason": "The browser reached a safe preparation checkpoint"},
                )
                return
            if status == "auth_required":
                db.execute(
                    browser_sessions.update()
                    .where(browser_sessions.c.application_id == row.id)
                    .values(authenticated_at=None)
                )
                request_authentication(db, request, actor, row)
                return
            if status != "prepared":
                reason = (
                    "An unapproved required screening question needs candidate input"
                    if status == "needs_input"
                    else "The browser could not safely prepare the fixture"
                )
                transition(
                    db,
                    request,
                    actor,
                    row,
                    "blocked",
                    detail={
                        "reason": reason,
                        **({"steps": result["steps"]} if "steps" in result else {}),
                    },
                )
                return
            if "steps" in result:
                transition(db, request, actor, row, "preparing", detail={"steps": result["steps"]})
            try:
                if not actor:
                    raise HTTPException(409, "The candidate is inactive")
                if not agent_permits(db, row):
                    transition(db, request, actor, row, "prepared", approval=None)
                    return
                if row.preparation_only:
                    verify_current(db, actor, row)
                    validate_execution_method(db, actor, row)
                    transition(
                        db,
                        request,
                        actor,
                        row,
                        "prepared",
                        preparation_only=False,
                        browser_prepared_key=row.manifest_key,
                        approval=None,
                        detail={
                            "reason": "Browser preparation finished. Review and authorize submission."
                        },
                    )
                    return
                require_approval(row, row.manifest_key, state="preparing")
                require_platform_submission_capacity(db, row)
                manifest = verify_current(db, actor, row)
                validate_execution_method(db, actor, row)
                uploads = approved_uploads(db, actor, manifest)
                if profile:
                    manifest["_fixture_profile"] = profile
            except HTTPException as error:
                transition(db, request, actor, row, "blocked", detail={"reason": str(error.detail)})
                return
            transition(db, request, actor, row, "submitting", attempted_at=now())

    try:
        confirmation = ADAPTERS[method].submit(identifier, manifest, uploads)
    except FixtureAuthenticationRequired:
        with engine.begin() as db:
            owner_for(db, identifier)
            row = db.execute(query.with_for_update()).mappings().one()
            if row.state == "submitting":
                db.execute(
                    browser_sessions.update()
                    .where(
                        browser_sessions.c.application_id == row.id,
                    )
                    .values(authenticated_at=None)
                )
                request_authentication(db, request, actor, row)
        return
    except Exception:  # noqa: BLE001
        with engine.begin() as db:
            row = db.execute(query.with_for_update()).mappings().one()
            if row.state == "submitting":
                transition(db, request, actor, row, "submission_uncertain")
        return
    with engine.begin() as db:
        owner_for(db, identifier)
        row = db.execute(query.with_for_update()).mappings().one()
        if row.state == "submitting":
            finish(
                db,
                request,
                actor,
                row,
                {
                    "source": method,
                    "reference": confirmation,
                    "artifacts": sent_files(manifest),
                },
            )


def prepare_browser(actor, manifest, identifier, uploads, session_id, policy):
    options = {
        "headed": policy.get("headed", True),
        "max_session_seconds": policy.get("max_session_seconds", 600),
        "idle_timeout_seconds": policy.get("idle_timeout_seconds", 600),
        "intervention_timeout_seconds": policy.get("intervention_timeout_seconds", 600),
    }
    try:
        if manifest["method"] == "fixture_adaptive":
            with model_access(actor, identifier) as controls:
                result = prepare_adaptive(manifest, controls, session_id, options)
                controls["outcome"] = result["state"]
                return result
        return {
            "state": ADAPTERS["fixture_playwright"].prepare(
                identifier, manifest, uploads, session_id, options
            )
        }
    except FixtureAuthenticationRequired:
        return {"state": "auth_required"}
    except Exception:  # noqa: BLE001
        return {"state": "blocked"}


def request_authentication(db, request, actor, row):
    transition(
        db,
        request,
        actor,
        row,
        "auth_required",
        attempted_at=None,
        approval=None,
        detail={
            "reason": "Sign in to the controlled portal through Live Browser, then review the application again"
        },
    )
