"""Live candidate decisions. No independent approval or execution state."""

from datetime import timedelta
from typing import Literal
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app import application_screening as screening
from app.application_models import applications
from app.candidate import (
    FactChange,
    candidate,
    candidate_snapshot,
    change_fact,
    fingerprint,
    scope,
    summary,
    version,
)
from app.db import now, owned
from app.library_models import fact_evidence, library_documents
from app.models import candidate_versions, facts, runs
from app.recruitment_models import events
from app.security import DB, Actor

router = APIRouter(prefix="/decisions")
HISTORY = "decision-resolved"
WAIT = {
    "agent_work",
    "pending_check",
    "workload_limit",
    "budget",
    "budget_blocked",
    "queued",
    "preparing",
    "submitting",
    "platform",
    "form_busy",
    "form_running",
    "form_queued",
}
LABELS = {
    "cv_fact_review": "Review CV suggestions",
    "vacancy_descriptions": "Complete job descriptions",
    "search_budget": "Review search budget",
    "search_configuration": "Check search settings",
    "search_rate_limit": "Search temporarily limited",
    "agent_work": "Agent activity",
    "pending_check": "Waiting for capacity",
    "workload_limit": "Waiting for capacity",
    "budget": "Allowance exhausted",
    "budget_blocked": "Allowance exhausted",
    "queued": "In the queue",
    "preparing": "Preparing application",
    "submitting": "Sending application",
    "submission_uncertain": "Verify submission",
    "manual_handoff": "Manual application",
    "individual_approval": "Review application",
    "prepared": "Review application",
    "approved": "Continue application",
    "blocked": "Review stopped application",
    "paused": "Check the browser",
    "auth_required": "Sign in to continue",
    "document_awaiting_approval": "Review documents",
    "document_requires_review": "Check document details",
    "document_blocked": "Check document issues",
    "assessment_review": "Review assessment",
    "cv_failed": "Retry CV processing",
    "language_review": "Check language requirements",
    "details_pending": "Complete job description",
    "employer_missing": "Confirm employer",
    "authentication_required": "Reconnect account",
    "authorization_restricted": "Reconnect account",
    "ai_access": "Check OpenAI access",
    "authentication_expired": "Reconnect account",
    "work_authorization": "Check work eligibility",
    "needs_input": "Answer a screening question",
    "form_busy": "Waiting for capacity",
    "form_waiting": "Complete missing answers",
    "form_interrupted": "Resume preparation",
    "form_auth_required": "Check sign-in requirements",
    "form_review_ready": "Review form",
    "form_blocked": "Check form requirements",
    "fact_review": "Verify profile suggestion",
    "evidence": "Check extracted information",
    "association": "Match recruitment message",
    "invitation": "Review interview update",
    "profile": "Complete your profile",
    "policy": "Review Autopilot settings",
    "platform": "Platform assistance needed",
}


def identity(owner, kind, entity):
    return fingerprint([str(owner), kind, str(entity)])


def additional(db, actor, owner):
    from app import delegation
    from app.agent_policy import get_agent

    activities = {
        "job-discovery": "Finding vacancies",
        "job-assessment": "Assessing vacancies",
        "document-preparation": "Preparing documents",
    }
    for task in db.execute(
        sa.select(runs.c.id, runs.c.run_type, runs.c.status).where(
            owned(runs, actor),
            runs.c.run_type.in_(tuple(activities)),
            runs.c.status.in_(("running", "queued")),
            runs.c.trigger_type == "agent",
        )
    ):
        yield {
            "id": task.id,
            "state": task.status,
            "code": "agent_work",
            "title": activities[task.run_type],
            "reason": "Your agent is handling this work in the background.",
            "href": "/agent",
        }
    cv_facts = {}
    for row in db.execute(
        sa.select(facts).where(scope(facts, owner), facts.c.status == "pending")
    ).mappings():
        if row.cv_id:
            cv_facts[row.cv_id] = cv_facts.get(row.cv_id, 0) + 1
            continue
        yield {
            "id": row.id,
            "state": "fact_review",
            "title": row.section.replace("-", " ").capitalize(),
            "reason": "Check this suggestion before it becomes part of your verified profile.",
            "href": "/profile",
            "section": row.section,
            "proposal": row.value,
            "_basis": str(row.updated_at),
        }
    for cv_id, count in cv_facts.items():
        yield {
            "id": cv_id,
            "code": "cv_fact_review",
            "state": "fact_review",
            "title": "Review CV suggestions",
            "reason": f"Review {count} suggested facts before they can support matching.",
            "href": "/setup",
        }
    for row in db.execute(
        sa.select(fact_evidence, library_documents.c.title)
        .join(library_documents, library_documents.c.id == fact_evidence.c.document_id)
        .where(
            scope(fact_evidence, owner),
            scope(library_documents, owner),
            library_documents.c.archived_at.is_(None),
            fact_evidence.c.status.in_(("pending", "deferred", "reconfirm")),
        )
    ).mappings():
        yield {
            "id": row.id,
            "state": row.status,
            "code": "evidence",
            "title": row.title,
            "reason": "Compare the suggested information with your document before verifying.",
            "href": f"/profile?tab=documents&document={row.document_id}",
            "section": row.section,
            "proposal": row.proposed,
            "excerpt": row.excerpt,
            "document_id": row.document_id,
        }
    for row in db.execute(
        sa.select(events)
        .where(
            scope(events, owner),
            sa.or_(
                events.c.association.in_(("unmatched", "ambiguous", "probable")),
                events.c.category.in_(("interview_invited", "interview_rescheduled")),
            ),
            events.c.category != "unrelated",
            events.c.association != "rejected",
        )
        .order_by(events.c.created_at.desc())
    ).mappings():
        unmatched = row.association in {"unmatched", "ambiguous", "probable"}
        if not unmatched and (
            row.category not in {"interview_invited", "interview_rescheduled"}
            or row.evidence.get("reviewed_for") == str(row.application_id)
        ):
            continue
        yield {
            "id": row.id,
            "state": row.category,
            "code": "association" if unmatched else "invitation",
            "title": row.evidence.get("subject") or "Recruitment message",
            "reason": "Choose the related application or reject the match."
            if unmatched
            else "Check the invitation and reply directly to the employer. Marking it reviewed sends no reply.",
            "href": ("/mailbox" if unmatched else "/interviews") + f"?event={row.id}",
            "application_id": row.application_id,
            "_basis": row.association,
        }
    agent = get_agent(db, owner)
    if agent and agent.policy["mode"] != "discovery":
        profile = summary(db, owner)
        labels = {
            "personal_details": "personal details",
            "professional_history": "professional experience",
            "languages": "languages",
            "target_roles": "target roles",
            "professional_threshold": "your match threshold",
        }
        missing = [labels[key] for key, ready in profile["checks"].items() if not ready]
        if agent.policy["mode"] != "assessment" and not profile["active_cv"]:
            missing.append("an active CV")
        if profile["reconfirmation_count"]:
            missing.append("previously verified facts affected by changes")
        if missing:
            yield {
                "id": owner,
                "state": "profile",
                "title": "Candidate profile",
                "reason": "Review " + ", ".join(missing) + " before the agent continues.",
                "href": "/profile",
            }
        personal = candidate_snapshot(db, owner, "personal-openai")
        if (
            personal
            and personal.value["source"] != "platform"
            and profile["provider_status"] != "connected"
        ):
            yield {
                "id": owner,
                "state": "ai_access",
                "title": "OpenAI",
                "reason": personal.value.get(
                    "message", "Reconnect your key or explicitly choose platform AI."
                ),
                "href": "/settings?mode=easy",
            }
        elif profile["provider_status"] != "connected":
            yield {
                "id": owner,
                "state": "platform",
                "title": "Assessment service",
                "reason": "The platform administrator must verify the AI connection. No action is needed from you.",
                "href": "/agent",
            }
    saved = candidate_snapshot(db, owner, delegation.DOMAIN)
    if saved and saved.value.get("scope"):
        try:
            current = delegation.basis(db, actor, owner, saved.value["scope"])
        except HTTPException:
            current = None
        if current != saved.value:
            yield {
                "id": owner,
                "state": "policy",
                "title": "Delegation inactive",
                "reason": "Your previous scope no longer applies. Review or revoke it. Restricted employers remain unavailable.",
                "href": "/settings?tab=agent-policy",
            }


def project(db, actor, owner, items):
    if not owner:
        return []
    items.extend(additional(db, actor, owner))
    saved = candidate_snapshot(db, owner, screening.DOMAIN)
    result = {}
    missing = [
        i for i in items if i.get("code") == "details_pending" and i["href"].startswith("/jobs/")
    ]
    if len(missing) > 1:
        items = [i for i in items if i not in missing]
        items.append(
            {
                "id": owner,
                "code": "vacancy_descriptions",
                "state": "details_pending",
                "title": "Vacancies missing descriptions",
                "reason": "Review a vacancy or retry approved sources from Jobs.",
                "href": "/jobs",
                "affected": missing,
            }
        )
    for item in items:
        state = item["state"]
        if state.startswith("form_"):
            item["code"] = state
        code = item.setdefault("code", state)
        if (
            code == "needs_input"
            and item.get("question") == screening.QUESTION
            and item.get("employer")
        ):
            item["reuse_revision"] = saved.version if saved else 0
            item["_context"] = screening.reusable_context(db, owner)
        if code == "manual_handoff" and state == "prepared":
            item["reason"] = (
                "Automation is unavailable here. Review the manual route. Candidate consent cannot enable a restricted employer."
            )
        if code in {"budget", "budget_blocked"}:
            item["reason"] = (
                "Paid work is paused until allowance is available. Platform limits require an administrator."
            )
        if code == "workload_limit":
            item["reason"] = "Autopilot has reached its workload limit. Wait for capacity."
        urgent = state == "submission_uncertain"
        if urgent:
            acknowledgement = db.scalar(
                sa.select(events.c.id)
                .where(
                    scope(events, owner),
                    events.c.application_id == item["id"],
                    events.c.category == "acknowledged",
                    events.c.association.in_(("matched", "manual")),
                )
                .order_by(events.c.created_at.desc())
                .limit(1)
            )
            if acknowledgement:
                item["message_href"] = f"/mailbox?event={acknowledgement}"
        waiting = code in WAIT
        key = identity(owner, code, item["id"])
        item.update(
            status_label={
                "manual_handoff": "Awaiting confirmation",
                "submission_uncertain": "Outcome unknown",
                "approved": "Authorization on file",
                "paused": "Paused",
                "auth_required": "Sign-in required",
                "form_auth_required": "Sign-in required",
                "form_interrupted": "Interrupted",
                "authorization_restricted": "Reconnect account",
                "ai_access": "Check OpenAI access",
                "authentication_expired": "Connection expired",
                "deferred": "Deferred",
                "reconfirm": "Needs confirmation",
                "running": "Running",
                "queued": "Queued",
                "submitting": "In progress",
                "preparing": "In progress",
            }.get(state, "On hold" if waiting else "Pending review"),
            key=key,
            lane="waiting" if waiting else "attention",
            label=LABELS.get(
                code,
                "Review application form"
                if state.startswith("form_")
                else "Check application options",
            ),
            priority="Urgent"
            if urgent
            else "Waiting"
            if waiting
            else "High"
            if code in {"invitation", "auth_required", "manual_handoff"}
            else "Normal",
            consequence="No automatic retry. Sending again may create a duplicate."
            if urgent
            else "No action required from you right now."
            if waiting
            else "The interview may require a timely reply."
            if code == "invitation"
            else "The message remains unlinked."
            if code == "association"
            else "This information stays unverified."
            if "proposal" in item
            else "This step stays on hold until reviewed.",
            required_action=item["reason"],
        )
        if item.pop("_expired", False):
            item["status_label"] = "Authorization expired"
            item["reason"] = "Review the current details before authorizing this application again."
        if "affected" in item:
            item["affected_count"] = len(item["affected"])
            item["affected"] = [
                {k: v for k, v in vacancy.items() if k in {"id", "title", "employer", "href"}}
                for vacancy in item["affected"]
            ]
        item.setdefault("continue_elsewhere", True)
        item.setdefault("deduplication_key", f"{state}:{item['id']}")
        item["revision"] = fingerprint({k: str(v) for k, v in item.items()})
        item.pop("_basis", None)
        item.pop("_context", None)
        result[key] = item
    return sorted(
        result.values(), key=lambda i: ["Urgent", "High", "Normal", "Waiting"].index(i["priority"])
    )


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Resolution(Strict):
    revision: str
    action: Literal["accept", "reject", "link", "reviewed", "answer", "confirm"]
    answer: StrictBool | None = None
    reuse: StrictBool = False
    application_id: UUID | None = None
    reference: str = Field(default="", max_length=160)
    confirmed: StrictBool = False


def conflict():
    raise HTTPException(409, "This decision changed. Refresh and review the current details.")


@router.post("/items/{key}")
def resolve(key: str, data: Resolution, request: Request, actor: Actor, db: DB):
    from app import application_api, library_api, recruitment_api
    from app.agent_api import interventions

    owner = candidate(db, actor, lock=True)
    item = next((i for i in interventions(db, actor) if i["key"] == key), None)
    if not item or item["revision"] != data.revision or item["lane"] != "attention":
        conflict()
    code, identifier = item["code"], item["id"]
    action = data.action
    if code == "fact_review" and action in {"accept", "reject"}:
        change_fact(
            item["section"], FactChange(reject=action == "reject"), request, actor, db, identifier
        )
    elif code == "evidence" and action in {"accept", "reject"}:
        library_api.review(
            item["document_id"], identifier, library_api.Review(decision=action), actor, db, request
        )
    elif code == "association" and (
        action == "reject" or (action == "link" and data.application_id)
    ):
        recruitment_api.link(
            identifier,
            recruitment_api.Association(
                application_id=data.application_id, reject=action == "reject"
            ),
            request,
            db,
            actor,
        )
    elif code == "invitation" and action == "reviewed":
        db.execute(
            events.update()
            .where(scope(events, owner), events.c.id == identifier)
            .values(
                evidence=events.c.evidence.concat({"reviewed_for": str(item["application_id"])})
            )
        )
    elif (
        code == "needs_input"
        and action == "answer"
        and data.answer is not None
        and item["question"] == screening.QUESTION
    ):
        application_api.answer_question(
            identifier, application_api.ScreeningAnswer(answer=data.answer), request, actor, db
        )
        if data.reuse:
            if "reuse_revision" not in item:
                conflict()
            instant = now()
            version(
                db,
                owner,
                screening.DOMAIN,
                {
                    "answer": data.answer,
                    "employer": item["employer"],
                    "question": screening.QUESTION,
                    "source": str(identifier),
                    "confirmed": instant.isoformat(),
                    "context": screening.reusable_context(db, owner),
                    "expires": (instant + timedelta(days=30)).isoformat(),
                },
            )
    elif (
        item["state"] in {"submission_uncertain", "manual_handoff"}
        and action == "confirm"
        and data.confirmed
        and data.reference.strip()
    ):
        application_api.resolve(
            identifier,
            application_api.Confirmation(submitted=True, reference=data.reference),
            request,
            actor,
            db,
        )
    else:
        raise HTTPException(422, "Choose a supported action and supply the required information.")
    version(
        db,
        owner,
        HISTORY,
        {
            "key": key,
            "label": item["label"],
            "action": action,
            "href": item["href"],
            "at": now().isoformat(),
        },
    )
    return {"resolved": True}


class Edit(Strict):
    revision: int
    answer: StrictBool | None


@router.get("/availability")
def availability(actor: Actor, db: DB):
    return screening.saved_answer(db, candidate(db, actor))


@router.put("/availability")
def edit(data: Edit, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    saved = screening.saved_answer(db, owner)
    if not saved or saved["revision"] != data.revision:
        conflict()
    value = {}
    if data.answer is not None:
        if not saved["active"]:
            conflict()
        instant = now()
        value = {k: v for k, v in saved.items() if k not in {"revision", "active"}}
        value.update(
            answer=data.answer,
            confirmed=instant.isoformat(),
            expires=(instant + timedelta(days=30)).isoformat(),
        )
    version(db, owner, screening.DOMAIN, value)
    return screening.saved_answer(db, owner)


@router.get("/history")
def history(actor: Actor, db: DB, offset: int = Query(0, ge=0)):
    owner = candidate(db, actor)
    records = sa.select(
        candidate_versions.c.id,
        candidate_versions.c.created_at,
        candidate_versions.c.value["label"].as_string().label("label"),
        candidate_versions.c.value["action"].as_string().label("action"),
        candidate_versions.c.value["href"].as_string().label("href"),
    ).where(scope(candidate_versions, owner), candidate_versions.c.domain == HISTORY)
    finished = sa.select(
        applications.c.id,
        applications.c.finished_at,
        applications.c.manifest["title"].as_string(),
        applications.c.state,
        sa.literal("/applications?application=") + sa.cast(applications.c.id, sa.String),
    ).where(scope(applications, owner), applications.c.state.in_(("submitted", "cancelled")))
    from app.application_models import application_events as log
    from app.assessment_models import reviews
    from app.document_models import document_approvals as approvals
    from app.document_models import document_versions as docs
    from app.job_models import vacancies

    jobs = sa.literal("/jobs/") + sa.cast(vacancies.c.id, sa.String)
    title = vacancies.c.details["title"].as_string()
    assessments = (
        sa.select(
            reviews.c.id, reviews.c.resolved_at, title, sa.literal("Eligibility reviewed"), jobs
        )
        .join(vacancies, vacancies.c.id == reviews.c.job_id)
        .where(scope(reviews, owner), scope(vacancies, owner), reviews.c.status == "resolved")
    )
    documents = (
        sa.select(
            approvals.c.id,
            approvals.c.created_at,
            title,
            sa.case((docs.c.kind == "cv", "CV "), else_="Letter ") + approvals.c.decision,
            jobs,
        )
        .join(docs, docs.c.id == approvals.c.document_id)
        .join(vacancies, vacancies.c.id == docs.c.job_id)
        .where(scope(approvals, owner), scope(docs, owner), scope(vacancies, owner))
    )
    authorizations = (
        sa.select(
            log.c.id,
            log.c.created_at,
            applications.c.manifest["title"].as_string(),
            sa.literal("Application authorized"),
            sa.literal("/applications?application=") + sa.cast(applications.c.id, sa.String),
        )
        .join(applications, applications.c.id == log.c.application_id)
        .where(scope(log, owner), scope(applications, owner), log.c.event == "approved")
    )
    union = records.union_all(finished, assessments, documents, authorizations).subquery()
    return [
        dict(row)
        for row in db.execute(
            sa.select(union)
            .order_by(union.c.created_at.desc(), union.c.id.desc())
            .offset(offset)
            .limit(25)
        ).mappings()
    ]
