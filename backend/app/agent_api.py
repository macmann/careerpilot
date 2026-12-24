"""Candidate-facing agent controls and durable workflow activity."""

from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.dialects.postgresql import insert

from app.agent_models import agents, stages
from app.agent_policy import AgentPolicy, get_agent
from app.agent_service import readiness
from app.application_models import application_events, applications
from app.candidate import candidate, scope
from app.db import audit, now, owned
from app.job_models import vacancies
from app.models import runs
from app.security import DB, Actor

router = APIRouter(prefix="/agent")

INTERVENTIONS = {
    "queued": "Waiting for the agent to start",
    "preparing": "The agent is preparing your application",
    "submitting": "Submission in progress. Do not send again.",
    "manual_handoff": "Check whether you submitted the application yourself",
    "approved": "Review authorization and continue the application",
    "prepared": "Review and authorize the application",
    "needs_input": "Supply a required screening answer",
    "auth_required": "Sign in through Live Browser",
    "paused": "Return control or defer the browser session",
    "submission_uncertain": "Verify the result before attempting another submission",
    "blocked": "Review why application processing stopped",
}
DOCUMENT_INTERVENTIONS = {
    "awaiting_approval": "Review and approve the prepared documents",
    "requires_review": "Review the document validation findings",
    "blocked": "Review the document preparation issues",
}


@router.get("")
def dashboard(db: DB, actor: Actor):
    owner = candidate(db, actor)
    row = get_agent(db, owner)
    policy = AgentPolicy.model_validate(row.policy) if row else AgentPolicy()
    issues = readiness(db, actor, owner, policy)
    running = (
        db.execute(
            sa.select(runs.c.run_type, runs.c.started_at)
            .where(
                owned(runs, actor),
                runs.c.status == "running",
                runs.c.trigger_type == "agent",
                runs.c.started_at.is_not(None),
                runs.c.run_type.in_(("job-discovery", "job-assessment", "document-preparation")),
            )
            .order_by(runs.c.started_at.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )
    counts = dict(
        db.execute(
            sa.select(stages.c.stage, sa.func.count())
            .where(scope(stages, owner))
            .group_by(stages.c.stage)
        ).all()
    )
    activity = db.execute(
        sa.select(
            stages.c.id,
            stages.c.stage,
            stages.c.created_at,
            stages.c.job_id,
            stages.c.application_id,
            vacancies.c.details["title"].as_string().label("title"),
            runs.c.status.label("run_status"),
            applications.c.state.label("application_state"),
        )
        .join(vacancies, vacancies.c.id == stages.c.job_id)
        .outerjoin(runs, runs.c.id == stages.c.run_id)
        .outerjoin(applications, applications.c.id == stages.c.application_id)
        .where(scope(stages, owner))
        .order_by(stages.c.created_at.desc(), stages.c.id)
        .limit(15)
    ).mappings()
    return {
        "state": row.state
        if row
        else "incomplete"
        if any(item["severity"] == "blocking" for item in issues)
        else "ready",
        "policy": policy.model_dump(mode="json"),
        "issues": issues,
        "next_discovery_at": row.next_discovery_at if row else None,
        "next_feed_at": row.next_feed_at if row else None,
        "counts": counts,
        "running": dict(running) if running else None,
        "activity": [dict(item) for item in activity],
    }


@router.put("/settings")
def save(policy: AgentPolicy, request: Request, db: DB, actor: Actor):
    owner = candidate(db, actor, lock=True)
    if not owner:
        raise HTTPException(409, "Set up your candidate profile first")
    from app.delegation import revoke

    revoke(db, owner, actor, request)
    value = policy.model_dump(mode="json")
    db.execute(
        insert(agents)
        .values(candidate_id=owner, state="stopped", policy=value)
        .on_conflict_do_update(
            index_elements=[agents.c.candidate_id], set_={"policy": value, "next_tick_at": now()}
        )
    )
    queued = db.execute(
        sa.select(applications)
        .where(
            scope(applications, owner),
            applications.c.state == "queued",
            applications.c.approval["source"].as_string() == "agent_fixture",
        )
        .with_for_update()
    ).mappings()
    from app.application_api import transition

    for row in queued:
        if (
            policy.mode != "authorized"
            or not policy.fixture_authorized
            or policy.fixture_interview_available is None
            or policy.fixture_interview_available != row.manifest["screening"]["answer"]["value"]
        ):
            transition(
                db,
                request,
                actor,
                row,
                "prepared",
                approval=None,
                detail={"reason": "The controlled fixture authorization changed"},
            )
    audit(db, request.state.correlation, "agent.configuration_changed", "candidate", actor, owner)
    return dashboard(db, actor)


@router.post("/control/{action}")
def control(
    action: Literal[
        "activate", "pause", "resume", "stop", "emergency-stop", "discover", "gmail", "process"
    ],
    request: Request,
    db: DB,
    actor: Actor,
):
    owner = candidate(db, actor, lock=True)
    if not owner:
        raise HTTPException(409, "Set up your candidate profile first")
    row = get_agent(db, owner)
    policy = AgentPolicy.model_validate(row.policy) if row else AgentPolicy()
    if action in {"activate", "resume"}:
        issues = readiness(db, actor, owner, policy)
        if any(item["severity"] == "blocking" for item in issues):
            raise HTTPException(409, "Resolve the blocking setup items before activating")
        values = {
            "state": "active",
            "next_tick_at": now(),
            "next_discovery_at": now(),
            "next_feed_at": now(),
        }
    elif action in {"discover", "gmail", "process"}:
        if not row or row.state != "active":
            raise HTTPException(409, "Activate JobRovo before requesting work")
        values = {"next_tick_at": now()}
        if action == "discover":
            values["next_discovery_at"] = now()
            values["next_feed_at"] = now()
        if action == "gmail":
            from app.integration_models import mailboxes

            db.execute(mailboxes.update().where(scope(mailboxes, owner)).values(next_sync_at=now()))
    else:
        values = {"state": "paused" if action == "pause" else "stopped"}
        from app.application_api import transition

        if action != "pause":
            from app.delegation import revoke

            revoke(db, owner, actor, request)
        queued = (
            db.execute(
                sa.select(applications)
                .where(
                    scope(applications, owner),
                    applications.c.state == "queued",
                    applications.c.approval["source"]
                    .as_string()
                    .in_(("lever-supervised", "applicant-autopilot", "applicant-supervised")),
                )
                .with_for_update()
            )
            .mappings()
            .all()
        )
        for pending in queued:
            transition(
                db,
                request,
                actor,
                pending,
                "blocked",
                approval=None,
                detail={"reason": "Stopped before sending. Prepare a fresh approval."},
            )
    current = {"state": "stopped", "policy": policy.model_dump(mode="json"), **values}
    db.execute(
        insert(agents)
        .values(candidate_id=owner, **current)
        .on_conflict_do_update(index_elements=[agents.c.candidate_id], set_=values)
    )
    audit(db, request.state.correlation, f"agent.{action}", "candidate", actor, owner)
    return dashboard(db, actor)


@router.get("/action-required")
def interventions(db: DB, actor: Actor):
    from app.document_models import packages
    from app.document_store import package_view

    owner = candidate(db, actor)
    from app.application_api import effective_state

    rows = (
        db.execute(
            sa.select(applications, vacancies.c.details)
            .join(vacancies, vacancies.c.id == applications.c.job_id)
            .where(
                scope(applications, owner),
                applications.c.state.in_(tuple(INTERVENTIONS)),
            )
            .order_by(applications.c.created_at.desc())
        )
        .mappings()
        .all()
    )
    items = [
        {
            "id": item.id,
            "state": effective_state(item),
            "title": item.details.get("title"),
            "employer": item.details.get("employer"),
            "reason": INTERVENTIONS[effective_state(item)],
            "href": f"/browser?application={item.id}"
            if item.state in {"paused", "auth_required"}
            else f"/applications?application={item.id}",
        }
        for item in rows
    ]
    from app.agent_policy import effective_agent_policy, managed_application
    from app.form_api import summary as form_summary

    agent = get_agent(db, owner)
    policy = effective_agent_policy(db, agent.policy) if agent and agent.state == "active" else None

    for item, entry in zip(items, rows, strict=True):
        item.update(
            application_id=entry.id,
            method=(entry.approval or {}).get("source") or entry.manifest["method"],
            attempted_at=entry.attempted_at,
            _expired=entry.state == "approved"
            and (entry.approval or {}).get("expires_at", "") <= now().isoformat(),
            reference=(entry.receipt or {}).get("reference"),
            question=entry.manifest.get("screening", {}).get("question"),
            _basis=[entry.manifest_key, entry.approval, entry.browser_prepared_key],
            job_id=entry.job_id,
            destination=entry.manifest["destination"]["url"],
            code=item["state"],
            continue_elsewhere=True,
            deduplication_key=f"application:{entry.id}:{entry.state}",
        )
        if entry.manifest["destination"]["provider"] == "external" and entry.state == "prepared":
            from app.delegation import intervention

            item.update(intervention(db, actor, entry))
        if entry.manifest["destination"]["provider"] in {"lever", "external"}:
            item["href"] = f"/applications?application={entry.id}"
            if item["state"] == "submission_uncertain":
                item["reason"] = "Check for independent confirmation. Do not send again."
        if item["state"] != "prepared":
            continue
        if entry.manifest["destination"]["provider"] == "lever":
            from app.supervised import availability

            if availability(entry.id, actor, db)["available"]:
                item.update(
                    code="individual_approval",
                    method="provider-api",
                    reason="Review the information to transfer and decide whether to authorize submission.",
                )
            else:
                item.update(code="manual_handoff")
        if (
            entry.manifest["method"] in {"fixture_api", "fixture_playwright"}
            and policy
            and managed_application(db, entry.id)
        ):
            automatic = (
                policy.mode == "authorized"
                and policy.fixture_authorized
                and policy.fixture_interview_available is not None
                and policy.fixture_interview_available
                == entry.manifest["screening"]["answer"]["value"]
            )
            preparing = (
                entry.manifest["method"] == "fixture_playwright"
                and entry.browser_prepared_key != entry.manifest_key
            )
            prior = db.scalar(
                sa.select(
                    sa.exists().where(
                        application_events.c.application_id == entry.id,
                        application_events.c.event.in_(("paused", "auth_required")),
                    )
                )
            )
            if (automatic or preparing) and not prior:
                item.update(
                    code="pending_check",
                    reason="Waiting for the agent to complete preparation and safety checks.",
                )
        if entry.manifest["destination"]["provider"] == "synthetic":
            form = form_summary(db, actor, entry)
            item["_basis"].append(form.get("revision"))
            state = form.get("state", "available")
            item.update(
                state="form_" + state,
                reason={
                    "busy": "Waiting for a private browser to become available.",
                    "disabled": "Browser preparation is unavailable. Use the manual route if appropriate.",
                    "stale": "Review changed information before starting again.",
                    "waiting": "Resolve required application information",
                    "auth_required": "Sign-in or human verification required",
                    "review_ready": "Check the latest form review",
                    "blocked": "This form needs manual review",
                    "interrupted": "Restart interrupted preparation",
                }.get(state, "Review controlled application preparation"),
                href=f"/applications?application={entry.id}",
            )
    current = db.execute(
        sa.select(packages, vacancies.c.details)
        .join(vacancies, vacancies.c.id == packages.c.job_id)
        .where(scope(packages, owner), packages.c.superseded_at.is_(None))
        .order_by(packages.c.created_at.desc())
    ).mappings()
    for package in current:
        status = package_view(db, actor, owner, package, check_files=False)["status"]
        if status in DOCUMENT_INTERVENTIONS:
            items.append(
                {
                    "id": package.id,
                    "job_id": package.job_id,
                    "code": "document_" + status,
                    "state": status,
                    "title": package.details.get("title"),
                    "employer": package.details.get("employer"),
                    "reason": DOCUMENT_INTERVENTIONS[status],
                    "href": f"/jobs/{package.job_id}",
                }
            )
    from app.assessment_api import pending_reviews
    from app.assessment_models import assessment_runs
    from app.assessment_store import view as assessment_view
    from app.document_models import document_runs
    from app.integration_models import integrations
    from app.job_api import processing_jobs
    from app.job_store import record

    busy = processing_jobs(db, owner)
    profile_issue = None
    from app.assessment_store import profile_inputs

    reviews = pending_reviews(actor, db, limit=None, offset=0)
    profile = profile_inputs(db, owner) if reviews else None
    for review in reviews:
        job_id = review["job_id"]
        if str(job_id) in busy:
            continue
        job = record(db, owner, job_id)
        from app.assessment_store import current_inputs

        live = assessment_view(db, owner, job, current_inputs(db, owner, job, profile=profile))
        if not live["current"] or live["decision"]["id"] != review["decision_id"]:
            continue
        if review["assessment"].get("provisional") and live["coverage"]["incomplete"]:
            if not profile_issue:
                profile_issue = {
                    "id": owner,
                    "state": "profile",
                    "code": "profile",
                    "title": "Review your professional experience",
                    "reason": "Confirm missing experience once to update affected vacancy assessments.",
                    "href": "/profile",
                    "affected": [],
                }
                items.append(profile_issue)
            profile_issue["affected"].append(
                {
                    "id": job_id,
                    "title": job.details.get("title"),
                    "employer": job.details.get("employer"),
                    "href": f"/jobs/{job_id}",
                }
            )
            continue
        items.append(
            {
                "id": review["id"],
                "state": "assessment_review",
                "code": "language_review"
                if (review["assessment"].get("language") or {}).get("status") == "review"
                else "assessment_review",
                "title": review["vacancy"].get("title"),
                "employer": review["vacancy"].get("employer"),
                "reason": review["assessment"].get("error")
                or "Review the assessment and its supporting evidence",
                "href": f"/jobs/{review['job_id']}",
            }
        )
    from app import enrichment
    from app.agent_policy import permits
    from app.models import ai_jobs, cv_versions, runs

    last_cv = db.execute(
        sa.select(runs.c.id, runs.c.status, runs.c.result)
        .join(ai_jobs, ai_jobs.c.execution_id == runs.c.id)
        .join(cv_versions, cv_versions.c.id == ai_jobs.c.cv_id)
        .where(
            scope(ai_jobs, owner),
            cv_versions.c.active,
            runs.c.run_type.in_(("cv-extraction", "cv-parsing")),
        )
        .order_by(runs.c.created_at.desc(), runs.c.id.desc())
        .limit(1)
    ).first()
    if last_cv and (last_cv.status == "failed" or (last_cv.result or {}).get("partial")):
        related = db.execute(
            sa.select(vacancies.c.id, vacancies.c.details)
            .where(
                scope(vacancies, owner),
                vacancies.c.merged_into.is_(None),
                vacancies.c.state == "pending_assessment",
            )
            .order_by(vacancies.c.last_seen_at.desc(), vacancies.c.id)
        ).all()
        items.append(
            {
                "id": owner,
                "state": "cv_failed",
                "title": "Review your CV",
                "reason": "Review the saved CV and retry incomplete analysis.",
                "affected": [
                    {
                        "id": j.id,
                        "title": j.details.get("title"),
                        "employer": j.details.get("employer"),
                        "href": f"/jobs/{j.id}",
                    }
                    for j in related
                ],
                "href": "/setup",
            }
        )
    elif last_cv and last_cv.status in {"running", "queued"}:
        items.append(
            {
                "id": owner,
                "code": "agent_work",
                "state": last_cv.status,
                "title": "Reviewing your CV",
                "reason": "Your career history is being prepared for review.",
                "href": "/setup",
            }
        )
    jobs = (
        db.execute(
            sa.select(vacancies)
            .where(
                scope(vacancies, owner),
                vacancies.c.merged_into.is_(None),
                sa.or_(
                    vacancies.c.state == "details_pending",
                    sa.and_(
                        vacancies.c.state == "pending_assessment",
                        vacancies.c.details["employer"].as_string().is_(None),
                    ),
                ),
            )
            .order_by(vacancies.c.last_seen_at.desc())
        )
        .mappings()
        .all()
    )
    retrieval = enrichment.states(db, owner, jobs)
    auto = bool(retrieval) and permits(db, owner, "discovery")
    shared_search = {}
    for job in jobs:
        info = retrieval.get(job.id)
        if info and info.get("shared"):
            if info["shared"] not in shared_search:
                shared_search[info["shared"]] = {
                    "id": owner,
                    "code": "search_" + info["shared"],
                    "state": "details_pending",
                    "title": "Automatic job search",
                    "reason": info["reason"],
                    "href": "/settings?tab=vacancy-search",
                    "affected": [],
                }
                items.append(shared_search[info["shared"]])
            shared_search[info["shared"]]["affected"].append(
                {
                    "id": job.id,
                    "title": job.details.get("title"),
                    "employer": job.details.get("employer"),
                    "href": f"/jobs/{job.id}",
                }
            )
            continue
        if info and (
            info["state"] == "retrieving"
            or (auto and info["state"] in {"retrieval_available", "retry_pending"})
        ):
            continue
        items.append(
            {
                "id": job.id,
                "state": "details_pending",
                "code": "details_pending" if info else "employer_missing",
                "title": job.details.get("title"),
                "employer": job.details.get("employer"),
                "reason": info["reason"]
                if info
                else "Confirm the employer before application preparation. Matching can continue.",
                "href": f"/jobs/{job.id}",
            }
        )
    for source in db.execute(
        sa.select(integrations).where(
            scope(integrations, owner), integrations.c.enabled, integrations.c.deleted_at.is_(None)
        )
    ).mappings():
        if source.health.get("status") in {
            "authentication_required",
            "authentication_expired",
            "authorization_restricted",
        }:
            managed = source.platform_version and source.provider != "gmail"
            tab = {"gmail": "email", "mcp": "mcp"}.get(source.provider, "job-sources")
            items.append(
                {
                    "id": source.id,
                    "code": "platform" if managed else source.health["status"],
                    "state": source.health["status"],
                    "title": source.name,
                    "reason": "The platform administrator must reconnect this shared provider."
                    if managed
                    else "Reconnect the integration to continue monitoring",
                    "href": "/settings?mode=easy"
                    if source.provider == "gmail"
                    else f"/integrations?tab={tab}&connection={source.id}",
                }
            )
    for table in (assessment_runs, document_runs):
        report = (
            db.execute(
                sa.select(table.c.execution_id, table.c.report)
                .where(
                    scope(table, owner),
                )
                .order_by(table.c.created_at.desc(), table.c.id.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        if report and any(item["state"] == "budget_blocked" for item in report.report["items"]):
            items.append(
                {
                    "id": report.execution_id,
                    "state": "budget_blocked",
                    "title": "Workflow budget",
                    "reason": "Review the configured limits before retrying paid work",
                    "href": "/settings",
                }
            )
    from app.decision_centre import project

    return project(db, actor, owner, items)


@router.get("/browser-capacity")
def browser_capacity(actor: Actor, db: DB):
    from app.browser_api import live_capacity

    owner = candidate(db, actor)
    queued = db.scalar(
        sa.select(sa.func.count())
        .select_from(applications)
        .where(
            scope(applications, owner),
            applications.c.state == "queued",
            applications.c.manifest["method"]
            .as_string()
            .in_(("fixture_playwright", "fixture_adaptive")),
        )
    )
    return {**live_capacity(), "queued": queued}


@router.get("/events")
def events(db: DB, actor: Actor):
    owner = candidate(db, actor)
    rows = db.execute(
        sa.select(
            application_events.c.id,
            application_events.c.application_id,
            applications.c.job_id,
            application_events.c.event,
            application_events.c.details,
            application_events.c.created_at,
        )
        .join(applications, applications.c.id == application_events.c.application_id)
        .where(scope(application_events, owner), scope(applications, owner))
        .order_by(application_events.c.created_at.desc(), application_events.c.id)
        .limit(100)
    ).mappings()
    return [dict(row) for row in rows]
