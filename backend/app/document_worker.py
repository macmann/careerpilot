"""Bounded candidate document preparation on the existing execution queue."""

from time import monotonic
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert

from app.assessment_worker import owner_active
from app.candidate import configuration
from app.candidate_schemas import Documents
from app.db import audit, engine, now
from app.document_models import document_runs
from app.document_store import prepare_vacancy
from app.logging_config import service_logger
from app.models import runs
from app.operations import app

TASK = "document-preparation"
log = service_logger("documents")


def enqueue(db, actor, owner, ids, options, calls, correlation, trigger="manual"):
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
        raise HTTPException(409, "A document preparation run is already active")
    db.execute(
        document_runs.insert().values(
            candidate_id=owner,
            execution_id=identifier,
            configuration={"jobs": [str(job) for job in ids], "options": options, "calls": calls},
            report={"status": "queued", "items": [], "ai_calls": 0},
        )
    )
    audit(db, correlation, "documents.queued", "execution", actor, identifier)
    return identifier


def publish(identifier):
    try:
        process.apply_async(args=[str(identifier)], retry=False)
        return True
    except (OperationalError, RedisError, OSError):
        return False


def outbox():
    with engine.connect() as db:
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


@app.task(name="careerpilot.prepare_documents", soft_time_limit=235, time_limit=245)
def process(identifier):
    identifier = UUID(identifier)
    start = monotonic()
    run_filter = document_runs.c.execution_id == identifier
    with engine.begin() as db:
        from app.agent_policy import permits

        owner = db.scalar(
            sa.select(document_runs.c.candidate_id)
            .join(runs, runs.c.id == document_runs.c.execution_id)
            .where(runs.c.id == identifier, runs.c.trigger_type == "agent")
        )
        if owner and not permits(db, owner, "documents"):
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
            "documents.started",
            extra={
                "execution_id": run.id,
                "correlation_id": run.correlation_id,
                "operation": run.run_type,
            },
        )
        row = db.execute(sa.select(document_runs).where(run_filter)).mappings().one()
        report = {**row.report, "status": "running"}
        db.execute(document_runs.update().where(run_filter).values(report=report))

    def active():
        with engine.connect() as db:
            return not db.scalar(
                sa.select(document_runs.c.cancelled_at).where(run_filter)
            ) and owner_active(
                db,
                run,
                row.candidate_id,
            )

    if run.trigger_type == "scheduled":
        with engine.connect() as db:
            settings = Documents.model_validate(configuration(db, row.candidate_id, "documents"))
        if settings.preparation_mode == "manual":
            with engine.begin() as db:
                db.execute(document_runs.update().where(run_filter).values(cancelled_at=now()))
    configuration_snapshot = row.configuration
    allowance = {"calls": configuration_snapshot["calls"], "tokens": 0}
    finished = 0
    for job in configuration_snapshot["jobs"]:
        if not active() or monotonic() - start > 180:
            break
        try:
            item = prepare_vacancy(
                run,
                run,
                row.candidate_id,
                UUID(job),
                configuration_snapshot["options"],
                allowance,
                active,
            )
        except HTTPException as error:
            item = {"state": "blocked", "error": str(error.detail)}
        except Exception as error:  # noqa: BLE001
            log.warning(
                "documents.failed",
                extra={"execution_id": identifier, "error_category": type(error).__name__},
            )
            item = {"state": "failed", "error": "Document preparation could not finish"}
        finished += int(item["state"] in {"ready", "awaiting_approval"})
        report["items"].append({"job_id": job, **item})
        report["ai_calls"] = configuration_snapshot["calls"] - allowance["calls"]
        with engine.begin() as db:
            db.execute(document_runs.update().where(run_filter).values(report=report))
    with engine.begin() as db:
        db.execute(sa.select(runs.c.id).where(runs.c.id == identifier).with_for_update())
        cancelled = db.scalar(sa.select(document_runs.c.cancelled_at).where(run_filter))
        status = (
            "completed"
            if finished == len(configuration_snapshot["jobs"])
            else "partially_completed"
            if finished
            else "failed"
        )
        if cancelled:
            status = "cancelled"
        report.update(
            status=status,
            duration_ms=round((monotonic() - start) * 1000),
            estimated_token_upper_bound=allowance["tokens"],
        )
        db.execute(document_runs.update().where(run_filter).values(report=report))
        db.execute(
            runs.update()
            .where(runs.c.id == identifier, runs.c.status == "running")
            .values(
                status="failed" if status == "failed" else "succeeded",
                completed_at=now(),
                result={"document_status": status},
            )
        )
        audit(db, run.correlation_id, f"documents.{status}", "execution", run, identifier)
        log.info(
            "documents.finished",
            extra={
                "execution_id": run.id,
                "correlation_id": run.correlation_id,
                "stage": status,
                "duration_ms": report["duration_ms"],
            },
        )


def auto_prepare(run, owner, items):
    from app.agent_policy import get_agent
    from app.assessment_store import view
    from app.job_store import record

    with engine.begin() as db:
        if get_agent(db, owner):
            return
        settings = Documents.model_validate(configuration(db, owner, "documents"))
        if settings.preparation_mode == "manual" or not owner_active(db, run, owner):
            return
        jobs = []
        for item in items:
            if item["state"] != "qualified":
                continue
            job_id = UUID(item["job_id"])
            try:
                status = view(db, owner, record(db, owner, job_id))
            except HTTPException:
                continue
            if not status["current"] or status["state"] != "qualified":
                continue
            score = status["decision"]["result"].get("score")
            if settings.preparation_mode == "automatic_above_score" and (
                score is None or score < settings.preparation_minimum_score
            ):
                continue
            jobs.append(job_id)
            if len(jobs) >= settings.max_batch:
                break
        if not jobs:
            return
        try:
            identifier = enqueue(
                db,
                run,
                owner,
                jobs,
                {"letter_requirement": "unknown"},
                settings.max_ai_calls,
                run.correlation_id,
                "scheduled",
            )
        except HTTPException:
            return
    publish(identifier)
