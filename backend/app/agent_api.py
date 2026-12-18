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
    rows = (
        db.execute(
            sa.select(applications, vacancies.c.details)
            .join(vacancies, vacancies.c.id == applications.c.job_id)
            .where(
                scope(applications, owner),
                applications.c.state.in_(tuple(INTERVENTIONS)),
            )
            .order_by(applications.c.created_at.desc())
            .limit(30)
        )
        .mappings()
        .all()
    )
    items = [
        {
            "id": item.id,
            "state": item.state,
            "title": item.details.get("title"),
            "employer": item.details.get("employer"),
            "reason": INTERVENTIONS[item.state],
            "href": f"/browser?application={item.id}"
            if item.state in {"paused", "auth_required"}
            else "/applications",
        }
        for item in rows
    ]
    from app.form_api import latest

    for item, entry in zip(items, rows, strict=True):
        item.update(
            application_id=entry.id,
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
        if entry.manifest["destination"]["provider"] == "synthetic":
            state = (latest(db, entry) or {}).get("state", "available")
            item.update(
                state="form_" + state,
                reason={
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
        .limit(30)
    ).mappings()
    for package in current:
        status = package_view(db, actor, owner, package, check_files=False)["status"]
        if status in DOCUMENT_INTERVENTIONS:
            items.append(
                {
                    "id": package.id,
                    "state": status,
                    "title": package.details.get("title"),
                    "employer": package.details.get("employer"),
                    "reason": DOCUMENT_INTERVENTIONS[status],
                    "href": f"/jobs/{package.job_id}",
                }
            )
    from app.assessment_api import pending_reviews
    from app.assessment_models import assessment_runs
    from app.document_models import document_runs
    from app.integration_store import active_integrations
    from app.models import facts

    for review in pending_reviews(actor, db, limit=20, offset=0):
        items.append(
            {
                "id": review["id"],
                "state": "assessment_review",
                "title": review["vacancy"].get("title"),
                "employer": review["vacancy"].get("employer"),
                "reason": "Review the assessment and its supporting evidence",
                "href": f"/jobs/{review['job_id']}",
            }
        )
    for job in db.execute(
        sa.select(vacancies.c.id, vacancies.c.details)
        .where(
            scope(vacancies, owner),
            vacancies.c.state == "details_pending",
            vacancies.c.merged_into.is_(None),
        )
        .order_by(vacancies.c.last_seen_at.desc())
        .limit(10)
    ).mappings():
        items.append(
            {
                "id": job.id,
                "state": "details_pending",
                "title": job.details.get("title"),
                "employer": job.details.get("employer"),
                "reason": "Add the complete job description before assessment",
                "href": f"/jobs/{job.id}",
            }
        )
    pending_fact = db.scalar(
        sa.select(facts.c.id)
        .where(
            scope(facts, owner),
            facts.c.status == "pending",
        )
        .limit(1)
    )
    if pending_fact:
        items.append(
            {
                "id": pending_fact,
                "state": "fact_review",
                "title": "Candidate profile",
                "reason": "Verify suggested facts before JobRovo uses them",
                "href": "/profile",
            }
        )
    for source in active_integrations(db, owner, include_gmail=True):
        if source.health.get("status") in {"authentication_required", "authentication_expired"}:
            items.append(
                {
                    "id": source.id,
                    "state": source.health["status"],
                    "title": source.provider,
                    "reason": "Reconnect the integration to continue monitoring",
                    "href": "/settings",
                }
            )
    for table in (assessment_runs, document_runs):
        report = (
            db.execute(
                sa.select(table.c.execution_id, table.c.report)
                .where(
                    scope(table, owner),
                )
                .order_by(table.c.created_at.desc())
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
    from app.recruitment_models import events

    for event in db.execute(
        sa.select(events.c.id, events.c.category, events.c.evidence)
        .where(
            scope(events, owner),
            events.c.association.in_(("unmatched", "ambiguous", "probable")),
            events.c.category.not_in(("unrelated",)),
        )
        .order_by(events.c.created_at.desc())
        .limit(15)
    ).mappings():
        items.append(
            {
                "id": event.id,
                "state": event.category,
                "title": event.evidence.get("subject") or "Recruitment message",
                "reason": "Review this recruitment message and select the related application",
                "href": "/mailbox",
            }
        )
    for item in items:
        item.setdefault("code", item["state"])
        item.setdefault("continue_elsewhere", True)
        item.setdefault("deduplication_key", f"{item['state']}:{item.get('id', item['href'])}")
        item["required_action"] = item["reason"]
    return items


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
        .where(scope(application_events, owner))
        .order_by(application_events.c.created_at.desc(), application_events.c.id)
        .limit(100)
    ).mappings()
    return [dict(row) for row in rows]
