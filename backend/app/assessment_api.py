"""Authenticated assessment, review and qualification endpoints."""

from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request

from app.assessment_models import artifacts, assessment_runs, decisions, reviews
from app.assessment_rules import EvidenceError, evidence_requirements
from app.assessment_schemas import AssessmentRequest, AssessmentSettings, ReviewResolution
from app.assessment_store import (
    SETTINGS,
    blocked,
    build_decision,
    correction_key,
    current_inputs,
    latest_decision,
    save_decision,
    settings_for,
    view,
)
from app.assessment_worker import enqueue, publish, select_jobs
from app.candidate import candidate, fingerprint, scope, snapshot, version
from app.db import audit, config, engine, now
from app.job_models import vacancies
from app.job_store import event, record
from app.models import ai_usage, runs
from app.security import DB, Actor, rate_limit

router = APIRouter()


@router.get("/assessments/settings")
def get_settings(actor: Actor, db: DB):
    return settings_for(db, candidate(db, actor))


@router.put("/assessments/settings")
def update_settings(data: AssessmentSettings, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True, create=True)
    number = version(db, owner, SETTINGS, data.model_dump(mode="json"))
    audit(
        db,
        request.state.correlation,
        "assessment.settings_changed",
        "candidate",
        actor,
        owner,
        {"version": number},
    )
    return data


def request_run(actor, correlation, data):
    rate_limit(f"assessment:{actor.user_id}", 30, 3600)
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        if not owner:
            raise HTTPException(409, "Set up a verified candidate profile first")
        settings = settings_for(db, owner)
        ids = select_jobs(db, owner, data.job_ids, data.search, settings.batch_size)
        from app.job_api import processing_jobs

        busy = processing_jobs(db, owner)
        ids = [i for i in ids if not busy.get(str(i), "").startswith("assessment_")]
        identifier = enqueue(db, actor, owner, ids, data.mode, correlation)
    if not publish(identifier) and not config.scheduler_enabled:
        with engine.begin() as db:
            db.execute(
                runs.update()
                .where(runs.c.id == identifier, runs.c.status == "queued")
                .values(
                    status="failed",
                    completed_at=now(),
                    error_summary="The task broker is unavailable",
                )
            )
        raise HTTPException(503, "The task broker is unavailable")
    return {"id": identifier, "status": "queued"}


@router.post("/assessments/run", status_code=202)
@router.post("/assessments/batch", status_code=202)
def assess(data: AssessmentRequest, request: Request, actor: Actor):
    return request_run(actor, request.state.correlation, data)


def run_query(owner):
    return (
        sa.select(
            assessment_runs,
            runs.c.status.label("execution_status"),
            runs.c.started_at,
            runs.c.completed_at,
            runs.c.error_summary,
        )
        .join(runs)
        .where(scope(assessment_runs, owner))
    )


def render_run(row):
    return {
        "id": row.execution_id,
        "created_at": row.created_at,
        "started_at": row.started_at,
        "completed_at": row.completed_at,
        "error_summary": row.error_summary,
        "report": {**row.report, "status": "failed"}
        if row.execution_status == "failed" and row.report["status"] in {"queued", "running"}
        else row.report,
    }


@router.get("/assessments/runs")
def assessment_runs_list(
    actor: Actor, db: DB, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)
):
    rows = db.execute(
        run_query(candidate(db, actor))
        .order_by(
            assessment_runs.c.created_at.desc(),
            assessment_runs.c.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).mappings()
    return [render_run(row) for row in rows]


@router.get("/assessments/runs/{identifier}")
def assessment_run(identifier: UUID, actor: Actor, db: DB):
    row = (
        db.execute(
            run_query(candidate(db, actor)).where(
                assessment_runs.c.execution_id == identifier,
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Assessment run not found")
    return render_run(row)


@router.post("/assessments/runs/{identifier}/cancel")
def cancel_run(identifier: UUID, request: Request, actor: Actor, db: DB):
    row = (
        db.execute(
            run_query(candidate(db, actor))
            .where(
                assessment_runs.c.execution_id == identifier,
            )
            .with_for_update(of=runs)
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Assessment run not found")
    if row.execution_status not in {"queued", "running"}:
        raise HTTPException(409, "The assessment run has already finished")
    terminal = row.execution_status == "queued"
    state = "cancelled" if terminal else "cancelling"
    db.execute(
        assessment_runs.update()
        .where(assessment_runs.c.id == row.id)
        .values(
            cancelled_at=now(),
            report={**row.report, "status": state},
        )
    )
    if terminal:
        db.execute(
            runs.update()
            .where(runs.c.id == identifier)
            .values(
                status="succeeded",
                completed_at=now(),
                result={"assessment_status": state},
            )
        )
    audit(
        db, request.state.correlation, "assessment.cancel_requested", "execution", actor, identifier
    )
    return {"status": state}


def assessment_artifacts(db, owner, entry):
    result = {}
    if not entry:
        return result
    for field in ("requirements_id", "language_id", "professional_id"):
        if identifier := entry.inputs.get(field):
            artifact = (
                db.execute(
                    sa.select(artifacts).where(
                        scope(artifacts, owner),
                        artifacts.c.id == UUID(identifier),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if artifact:
                result[field] = dict(artifact)
    return result


@router.get("/jobs/{job_id}/assessment")
def job_assessment(job_id: UUID, actor: Actor, db: DB):
    owner = candidate(db, actor)
    job = record(db, owner, job_id)
    inputs = current_inputs(db, owner, job)
    status = view(db, owner, job, inputs)
    selected = status["decision"]
    entry = (
        db.execute(
            sa.select(decisions).where(
                scope(decisions, owner),
                decisions.c.id == selected["id"],
            )
        )
        .mappings()
        .one()
        if selected
        else None
    )
    status["artifacts"] = assessment_artifacts(db, owner, entry)
    latest = (
        db.execute(
            run_query(owner)
            .where(assessment_runs.c.configuration["jobs"].contains([str(job_id)]))
            .order_by(assessment_runs.c.created_at.desc(), assessment_runs.c.id.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )
    if latest:
        report = render_run(latest)["report"]
        status["run"] = {
            "id": latest.execution_id,
            "status": report["status"],
            "stage": report.get("stage") if report.get("active_job") == str(job_id) else None,
            "item": next((i for i in report["items"] if i["job_id"] == str(job_id)), None),
        }
    status["verified_languages"] = [
        {"name": v["name"], "level": v["level"]} for v in inputs["languages"]
    ]
    return status


@router.get("/jobs/{job_id}/assessment-history")
def assessment_history(
    job_id: UUID,
    actor: Actor,
    db: DB,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    owner = candidate(db, actor)
    record(db, owner, job_id)
    return [
        dict(row)
        for row in db.execute(
            sa.select(decisions)
            .where(
                scope(decisions, owner),
                decisions.c.job_id == job_id,
            )
            .order_by(decisions.c.created_at.desc(), decisions.c.id.desc())
            .limit(limit)
            .offset(offset)
        ).mappings()
    ]


def assessment_section(job_id: UUID, kind: str, actor: Actor, db: DB):
    if kind not in {"requirements", "language-eligibility", "eligibility-gates"}:
        raise HTTPException(404, "Assessment section not found")
    status = job_assessment(job_id, actor, db)
    decision = (status["decision"] or {}).get("result", {})
    data = {
        "requirements": {
            "professional_and_additional": status["artifacts"].get("requirements_id"),
            "languages": status["artifacts"].get("language_id"),
        },
        "language-eligibility": decision.get("language"),
        "eligibility-gates": decision.get("additional"),
    }[kind]
    return {"current": status["current"], "state": status["state"], "data": data}


@router.get("/jobs/{job_id}/requirements")
def job_requirements(job_id: UUID, actor: Actor, db: DB):
    return assessment_section(job_id, "requirements", actor, db)


@router.get("/jobs/{job_id}/language-eligibility")
def job_language(job_id: UUID, actor: Actor, db: DB):
    return assessment_section(job_id, "language-eligibility", actor, db)


@router.get("/jobs/{job_id}/eligibility-gates")
def job_eligibility(job_id: UUID, actor: Actor, db: DB):
    return assessment_section(job_id, "eligibility-gates", actor, db)


@router.post("/jobs/{job_id}/assess", status_code=202)
def assess_one(job_id: UUID, request: Request, actor: Actor):
    return request_run(actor, request.state.correlation, AssessmentRequest(job_ids=[job_id]))


@router.post("/jobs/{job_id}/reassess", status_code=202)
def reassess_one(job_id: UUID, request: Request, actor: Actor):
    return request_run(
        actor, request.state.correlation, AssessmentRequest(job_ids=[job_id], mode="reassess")
    )


@router.post("/jobs/{job_id}/recalculate-eligibility", status_code=202)
def recalculate_one(job_id: UUID, request: Request, actor: Actor):
    return request_run(
        actor, request.state.correlation, AssessmentRequest(job_ids=[job_id], mode="recalculate")
    )


def review_query(owner):
    return (
        sa.select(
            reviews,
            vacancies.c.details.label("vacancy"),
            decisions.c.result.label("assessment"),
        )
        .join(vacancies, vacancies.c.id == reviews.c.job_id)
        .join(
            decisions,
            decisions.c.id == reviews.c.decision_id,
        )
        .where(scope(reviews, owner), vacancies.c.merged_into.is_(None))
    )


@router.get("/assessment-reviews")
def pending_reviews(
    actor: Actor, db: DB, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)
):
    owner = candidate(db, actor)
    return [
        dict(row)
        for row in db.execute(
            review_query(owner)
            .where(
                reviews.c.status == "pending",
            )
            .order_by(reviews.c.created_at.desc(), reviews.c.id.desc())
            .limit(limit)
            .offset(offset)
        ).mappings()
    ]


@router.get("/assessment-reviews/{review_id}")
def get_review(review_id: UUID, actor: Actor, db: DB):
    row = (
        db.execute(
            review_query(candidate(db, actor)).where(
                reviews.c.id == review_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Assessment review not found")
    return dict(row)


@router.post("/assessment-reviews/{review_id}/resolve")
def resolve_review(review_id: UUID, data: ReviewResolution, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    review = (
        db.execute(
            review_query(owner).where(
                reviews.c.id == review_id,
                reviews.c.status == "pending",
            )
        )
        .mappings()
        .one_or_none()
    )
    if not review:
        raise HTTPException(404, "Pending assessment review not found")
    job = record(db, owner, review.job_id)
    entry = latest_decision(db, owner, job.id)
    current = current_inputs(db, owner, job)
    if (
        not entry
        or entry.id != review.decision_id
        or entry.inputs["policy"] != current["policy_key"]
    ):
        raise HTTPException(409, "Recalculate this vacancy before resolving the stale review")
    resolution = {"action": data.action, "note": data.note}
    if data.action == "skip" and job.state != "applied":
        db.execute(
            vacancies.update()
            .where(vacancies.c.id == job.id)
            .values(
                state="skipped_manual",
                decision={**job.decision, "reason": data.note},
            )
        )
    if data.languages:
        if data.action != "resolved" or blocked(job, current):
            raise HTTPException(
                409, "This vacancy is not eligible for an interpretation correction"
            )
        current_language = entry.result.get("language", {})
        if current_language.get("status") != "review":
            raise HTTPException(409, "Only unresolved language interpretations can be corrected")
        try:
            corrected = evidence_requirements(
                data.languages.requirements, current["jd"].original, "L", human_correction=True
            )
        except EvidenceError as error:
            raise HTTPException(422, str(error)) from None
        original_rows = current_language["requirements"]
        if len(corrected) != len(original_rows):
            raise HTTPException(
                422, "A correction must preserve the evidence and every requirement"
            )
        for old, new in zip(original_rows, corrected, strict=True):
            fields = ("language", "code", "necessity", "group", "evidence", "condition")
            if any(old[field] != new[field] for field in fields) or (
                old["result"] != "review"
                and any(
                    old[field] != new[field]
                    for field in ("level", "lower", "upper", "interpretation")
                )
            ):
                raise HTTPException(422, "Only the unresolved interpretation may change")
        for old, new in zip(original_rows, corrected, strict=True):
            if old["result"] == "review" and old["level"] != new["level"] and new["level"]:
                new["human_reviewed"] = True
        loaded = assessment_artifacts(db, owner, entry)
        language = (
            db.execute(
                sa.select(artifacts).where(
                    scope(artifacts, owner),
                    artifacts.c.id == loaded["language_id"]["id"],
                )
            )
            .mappings()
            .one()
        )
        db.execute(
            artifacts.insert().values(
                candidate_id=owner,
                job_id=job.id,
                jd_id=current["jd"].id,
                execution_id=language.execution_id,
                stage="language-correction",
                fingerprint=correction_key(job, language),
                result={"requirements": corrected},
                metadata={"review": str(review.id), "actor": str(actor.user_id)},
            )
        )
        from types import SimpleNamespace

        result, refs, key = build_decision(
            db,
            owner,
            job,
            current,
            SimpleNamespace(**loaded["requirements_id"]),
            language,
            SimpleNamespace(**loaded["professional_id"]),
        )
        decision, _ = save_decision(db, owner, job, current, result, refs, key)
        resolution["new_decision_id"] = str(decision.id)
    db.execute(
        reviews.update()
        .where(reviews.c.id == review.id)
        .values(
            status="resolved",
            resolution=resolution,
            resolved_at=now(),
        )
    )
    event(
        db,
        owner,
        job.id,
        "assessment_review_resolved",
        {"review_id": str(review.id), "action": data.action},
    )
    audit(
        db,
        request.state.correlation,
        "assessment.review_resolved",
        "assessment_review",
        actor,
        review.id,
    )
    return {"status": "resolved", **resolution}


@router.get("/qualified-jobs")
def qualified_jobs(
    actor: Actor, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    owner = candidate(db, actor)
    selected = sa.exists(
        sa.select(decisions.c.id).where(
            decisions.c.job_id == vacancies.c.id,
            decisions.c.outcome == "qualified",
            scope(decisions, owner),
        )
    )
    rows = db.execute(
        sa.select(vacancies)
        .where(
            scope(vacancies, owner),
            vacancies.c.merged_into.is_(None),
            selected,
        )
        .order_by(vacancies.c.last_seen_at.desc(), vacancies.c.id)
        .limit(limit)
        .offset(offset)
    ).mappings()
    result = []
    for job in rows:
        status = view(db, owner, job)
        if status["state"] != "qualified" or not status["current"]:
            continue
        entry = status["decision"]
        profile = snapshot(db, owner, "professional-profile")
        documents = snapshot(db, owner, "documents")
        result.append(
            {
                "candidate_id": owner,
                "job_id": job.id,
                "vacancy": job.details,
                "jd_id": entry["jd_id"],
                "decision_id": entry["id"],
                "qualification_key": fingerprint(
                    {
                        "decision": str(entry["id"]),
                        "documents": documents.version if documents else 0,
                    }
                ),
                "verified_profile_version": profile.version if profile else 0,
                "document_settings_version": documents.version if documents else 0,
                "assessment_refs": entry["inputs"],
                "result": entry["result"],
                "qualified_at": entry["created_at"],
            }
        )
    return result


@router.get("/assessments/statistics")
@router.get("/assessments/cache-statistics")
def statistics(actor: Actor, db: DB):
    owner = candidate(db, actor)
    report = assessment_runs.c.report
    totals = (
        db.execute(
            sa.select(
                sa.func.count().label("runs"),
                sa.func.coalesce(sa.func.sum(report["ai_calls"].as_integer()), 0).label(
                    "recorded_calls"
                ),
                sa.func.coalesce(sa.func.sum(report["cached_stages"].as_integer()), 0).label(
                    "cache_hits"
                ),
            ).where(scope(assessment_runs, owner))
        )
        .mappings()
        .one()
    )
    usage = (
        db.execute(
            sa.select(
                sa.func.count().label("observed_attempts"),
                sa.func.sum(ai_usage.c.usage["total_tokens"].as_integer()).label("reported_tokens"),
                sa.func.sum(ai_usage.c.estimated_cost).label("estimated_cost_usd"),
                sa.func.count()
                .filter(ai_usage.c.estimated_cost.is_(None))
                .label("attempts_without_cost"),
            )
            .join(assessment_runs, assessment_runs.c.execution_id == ai_usage.c.execution_id)
            .where(
                scope(ai_usage, owner),
            )
        )
        .mappings()
        .one()
    )
    counts = dict(
        db.execute(
            sa.select(decisions.c.outcome, sa.func.count())
            .where(
                scope(decisions, owner),
            )
            .group_by(decisions.c.outcome)
        ).all()
    )
    return {**totals, **usage, "historical_outcomes": counts}
