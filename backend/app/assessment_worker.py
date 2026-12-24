"""Bounded assessment jobs using the existing execution queue and worker."""

from time import monotonic
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import HTTPException
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert

from app.ai_provider import ProviderError
from app.assessment_models import assessment_runs
from app.assessment_store import record_provider_review, run_vacancy, settings_for, view
from app.candidate import scope
from app.candidate_jobs import BudgetError
from app.db import audit, engine, now
from app.job_models import job_events, vacancies
from app.logging_config import service_logger
from app.models import memberships, profiles, runs, users, workspaces
from app.operations import app
from app.structured import OutputError, category

TASK = "job-assessment"
log = service_logger("assessment")


def select_jobs(db, owner, ids, search, limit, automatic=False):
    selection = sa.select(vacancies).where(
        scope(vacancies, owner),
        vacancies.c.merged_into.is_(None),
    )
    if ids:
        found = db.execute(selection.where(vacancies.c.id.in_(ids))).mappings().all()
        lookup = {row.id: row for row in found}
        if len(lookup) != len(set(ids)):
            raise HTTPException(404, "One or more vacancies were not found")
        if len(set(ids)) > limit:
            raise HTTPException(422, "Selection exceeds the configured assessment batch size")
        return list(dict.fromkeys(ids))
    selection = selection.where(vacancies.c.state == "pending_assessment")
    if search:
        selection = selection.where(
            sa.or_(
                *(
                    vacancies.c.details[field].as_string().icontains(search, autoescape=True)
                    for field in ("title", "employer", "location")
                )
            )
        )
    jobs = []
    for row in db.execute(
        selection.order_by(
            vacancies.c.last_seen_at.desc(),
            vacancies.c.id,
        ).limit(150)
    ).mappings():
        state = view(db, owner, row)
        if automatic and state["method_changed"]:
            continue
        if not state["current"] and (not state["blocking_reason"] or not automatic):
            jobs.append(row.id)
        if len(jobs) >= limit:
            break
    return jobs


def enqueue(db, actor, owner, ids, mode, correlation, trigger="manual"):
    if not ids:
        raise HTTPException(409, "No selected vacancies are awaiting assessment")
    settings = settings_for(db, owner)
    if mode == "reassess" and not settings.consent:
        raise HTTPException(409, "Enable AI assessment consent before requesting fresh inference")
    identifier = db.scalar(
        insert(runs)
        .values(
            workspace_id=actor.workspace_id,
            user_id=actor.user_id,
            run_type=TASK,
            status="queued",
            trigger_type=trigger,
            correlation_id=correlation,
        )
        .on_conflict_do_nothing()
        .returning(runs.c.id)
    )
    if not identifier:
        raise HTTPException(409, "An assessment run is already queued or running")
    db.execute(
        assessment_runs.insert().values(
            candidate_id=owner,
            execution_id=identifier,
            configuration={
                "jobs": [str(job) for job in ids],
                "mode": mode,
                "calls": settings.ai_calls_per_run,
            },
            report={"status": "queued", "items": [], "ai_calls": 0, "cached_stages": 0},
        )
    )
    audit(db, correlation, "assessment.queued", "execution", actor, identifier)
    return identifier


def publish(identifier):
    try:
        process.apply_async(args=[str(identifier)], retry=False)
        return True
    except (OperationalError, RedisError, OSError):
        return False


def auto_handoff(discovery_execution, actor, owner):
    from app.agent_policy import get_agent

    with engine.begin() as db:
        if get_agent(db, owner):
            return
        settings = settings_for(db, owner)
        if not settings.automatic or not settings.consent:
            return
        found = db.scalars(
            sa.select(job_events.c.job_id)
            .where(
                scope(job_events, owner),
                job_events.c.execution_id == discovery_execution,
                job_events.c.event.in_(("discovered", "description_versioned", "source_added")),
            )
            .distinct()
        ).all()
        if not found:
            return
        try:
            identifier = enqueue(
                db,
                actor,
                owner,
                select_jobs(db, owner, [], "", settings.batch_size, automatic=True),
                "assess",
                uuid4(),
                trigger="scheduled",
            )
        except HTTPException:
            return
    publish(identifier)


def outbox():
    with engine.begin() as db:
        queued = db.scalars(
            sa.select(runs.c.id)
            .where(
                runs.c.run_type == TASK,
                runs.c.status == "queued",
            )
            .order_by(runs.c.created_at)
            .limit(30)
        ).all()
    for identifier in queued:
        publish(identifier)


def owner_active(db, run, owner):
    if run.trigger_type == "agent":
        from app.agent_policy import permits

        stage = {"job-assessment": "assessment", "document-preparation": "documents"}[run.run_type]
        if not permits(db, owner, stage):
            return False
    return (
        db.scalar(
            sa.select(profiles.c.id)
            .join(
                users,
                profiles.c.owner_user_id == users.c.id,
            )
            .join(workspaces, profiles.c.workspace_id == workspaces.c.id)
            .join(
                memberships,
                sa.and_(
                    memberships.c.user_id == users.c.id,
                    memberships.c.workspace_id == workspaces.c.id,
                ),
            )
            .where(
                profiles.c.id == owner,
                profiles.c.workspace_id == run.workspace_id,
                profiles.c.owner_user_id == run.user_id,
                users.c.status == "active",
                ~users.c.must_change_password,
                workspaces.c.status == "active",
            )
        )
        == owner
    )


def cancelled(db, identifier):
    return (
        db.scalar(
            sa.select(assessment_runs.c.cancelled_at).where(
                assessment_runs.c.execution_id == identifier,
            )
        )
        is not None
    )


def report_update(db, identifier, report):
    db.execute(
        assessment_runs.update()
        .where(
            assessment_runs.c.execution_id == identifier,
        )
        .values(report=report)
    )


@app.task(name="careerpilot.assess_jobs", soft_time_limit=235, time_limit=245)
def process(identifier):
    identifier = UUID(identifier)
    started = monotonic()
    with engine.begin() as db:
        from app.agent_policy import permits

        owner = db.scalar(
            sa.select(assessment_runs.c.candidate_id)
            .join(runs, runs.c.id == assessment_runs.c.execution_id)
            .where(runs.c.id == identifier, runs.c.trigger_type == "agent")
        )
        if owner and not permits(db, owner, "assessment"):
            return
        run = (
            db.execute(
                runs.update()
                .where(
                    runs.c.id == identifier,
                    runs.c.run_type == TASK,
                    runs.c.status == "queued",
                )
                .values(status="running", started_at=now())
                .returning(runs)
            )
            .mappings()
            .one_or_none()
        )
        if not run:
            return
        log.info(
            "assessment.started",
            extra={
                "execution_id": run.id,
                "correlation_id": run.correlation_id,
                "operation": run.run_type,
            },
        )
        row = (
            db.execute(
                sa.select(assessment_runs).where(
                    assessment_runs.c.execution_id == identifier,
                )
            )
            .mappings()
            .one()
        )
        report = {**row.report, "status": "running"}
        report_update(db, identifier, report)
    allowance = {"calls": row.configuration["calls"], "tokens": 0}
    completed = 0

    def can_continue():
        with engine.connect() as db:
            return not cancelled(db, identifier) and owner_active(db, run, row.candidate_id)

    def progress(stage):
        report.update(stage=stage, active_job=job)
        with engine.begin() as db:
            report_update(db, identifier, report)

    for job in row.configuration["jobs"]:
        if not can_continue() or monotonic() - started > 180:
            break
        try:
            item = run_vacancy(
                run,
                run,
                row.candidate_id,
                UUID(job),
                row.configuration["mode"],
                allowance,
                can_continue,
                progress,
            )
            if item["state"] != "cancelled":
                completed += 1
        except BudgetError as error:
            item = {"state": "budget_blocked", "category": "budget", "error": str(error)}
        except ProviderError as error:
            detail = str(error)
            item = {
                "state": "configuration_blocked"
                if (detail.startswith(("Enable", "Save", "A required")))
                else "review_required",
                "error": detail,
            }
            item["category"] = category(error)
            if isinstance(error, OutputError):
                record_provider_review(run, row.candidate_id, UUID(job), detail)
        except HTTPException as error:
            item = {"state": "review_required", "error": str(error.detail)}
        except Exception as error:  # noqa: BLE001
            log.warning(
                "assessment.failed",
                extra={
                    "execution_id": identifier,
                    "error_category": type(error).__name__,
                },
            )
            item = {
                "state": "failed",
                "category": "internal",
                "error": "Assessment could not finish",
            }
        if item["state"].endswith("_required") and "error" not in item:
            item["category"] = "prerequisite"
        report["items"].append(
            {"job_id": job, "stage": report.get("stage"), "reference": str(identifier), **item}
        )
        report["cached_stages"] += item.get("cached_stages", 0)
        report["ai_calls"] = row.configuration["calls"] - allowance["calls"]
        with engine.begin() as db:
            report_update(db, identifier, report)
    with engine.begin() as db:
        db.execute(sa.select(runs.c.id).where(runs.c.id == identifier).with_for_update())
        states = {item["state"] for item in report["items"]}
        if cancelled(db, identifier):
            status = "cancelled"
        elif completed == len(row.configuration["jobs"]):
            status = "completed"
        elif completed:
            status = "partially_completed"
        else:
            status = (
                "budget_blocked"
                if "budget_blocked" in states
                else ("configuration_blocked" if "configuration_blocked" in states else "failed")
            )
        report.pop("active_job", None)
        report.pop("stage", None)
        items = report["items"]
        failed = sum(i["state"] in {"failed", "review_required"} for i in items)
        qualified = sum(i["state"] == "qualified" for i in items)
        rejected = sum(
            i["state"] in {"skipped_language", "skipped_low_match", "skipped_mandatory_requirement"}
            for i in items
        )
        review = sum(i["state"] == "requires_review" for i in items)
        assessed = qualified + rejected + review
        blocked = len(items) - assessed - failed
        report.update(
            summary={
                "processed": len(items),
                "assessed": assessed,
                "qualified": qualified,
                "not_qualified": rejected,
                "blocked": blocked,
                "failed": failed,
                "review": review,
            },
            business_status="cancelled"
            if status == "cancelled"
            else ("partial" if failed or blocked else "assessed")
            if assessed
            else "failed"
            if failed
            else "blocked",
            status=status,
            duration_ms=round((monotonic() - started) * 1000),
            estimated_token_upper_bound=allowance["tokens"],
        )
        report_update(db, identifier, report)
        changed = db.scalar(
            runs.update()
            .where(
                runs.c.id == identifier,
                runs.c.status == "running",
            )
            .values(
                status="succeeded"
                if status in {"completed", "partially_completed", "cancelled"}
                else "failed",
                completed_at=now(),
                result={"assessment_status": status},
                error_summary=None
                if completed
                else next(
                    (item["error"] for item in report["items"] if "error" in item),
                    None,
                ),
            )
            .returning(runs.c.id)
        )
        if changed:
            audit(db, run.correlation_id, f"assessment.{status}", "execution", run, identifier)
        log.info(
            "assessment.finished",
            extra={
                "execution_id": run.id,
                "correlation_id": run.correlation_id,
                "stage": status,
                "duration_ms": report["duration_ms"],
            },
        )
    if status in {"completed", "partially_completed"}:
        from app.document_worker import auto_prepare

        auto_prepare(run, row.candidate_id, report["items"])
