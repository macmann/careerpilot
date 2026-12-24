from datetime import timedelta
from uuid import UUID, uuid4

import sqlalchemy as sa
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from celery import Celery
from celery.signals import worker_ready
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert

from app.db import audit, config, engine, now, redis
from app.logging_config import service_logger
from app.models import memberships, runs, schedules, settings, users, workspaces
from app.service_health import SERVICE_TTL, WORKER_KEY, mark_ready
from app.storage import storage

log = service_logger("worker")
scheduler_log = service_logger("scheduler")
app = Celery(
    "careerpilot",
    broker=(config.celery_broker_url or config.redis_url).get_secret_value(),
    backend=config.celery_result_backend.get_secret_value()
    if config.celery_result_backend
    else None,
)
app.conf.update(
    task_ignore_result=True,
    imports=(
        "app.candidate_jobs",
        "app.discovery",
        "app.assessment_worker",
        "app.document_worker",
        "app.application_worker",
        "app.telegram_delivery",
    ),
    timezone="UTC",
    task_serializer="json",
    accept_content=["json"],
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=config.task_timeout_seconds - 5,
    task_time_limit=config.task_timeout_seconds,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": max(240, config.task_timeout_seconds + 30)},
    beat_schedule={"diagnostic-dispatch": {"task": "careerpilot.dispatch", "schedule": 10.0}}
    if config.scheduler_enabled
    else {},
)


def checks():
    result = {
        "backend": True,
        "postgresql": False,
        "migrations": False,
        "redis": False,
        "storage": False,
    }
    try:
        with engine.connect() as db:
            result["postgresql"] = db.scalar(sa.text("select 1")) == 1
            head = ScriptDirectory.from_config(AlembicConfig("alembic.ini")).get_current_head()
            result["migrations"] = (
                db.scalar(sa.text("select version_num from alembic_version")) == head
            )
    except (sa.exc.SQLAlchemyError, OSError):
        pass
    try:
        result["redis"] = bool(redis.ping())
    except RedisError:
        pass
    try:
        storage.probe()
        result["storage"] = True
    except OSError:
        pass
    return result


def queue(db, actor, correlation, trigger, schedule=None):
    value = (
        insert(runs)
        .values(
            workspace_id=actor.workspace_id,
            user_id=actor.user_id,
            correlation_id=correlation,
            run_type="diagnostic",
            status="queued",
            trigger_type=trigger,
            schedule_id=schedule.id if schedule else None,
            scheduled_for=schedule.next_execution_at if schedule else None,
        )
        .on_conflict_do_nothing()
        .returning(runs.c.id)
    )
    run_id = db.scalar(value)
    if run_id:
        audit(db, correlation, "diagnostic.queued", "execution", actor, run_id)
    return run_id


def send(run_id):
    try:
        diagnose.apply_async(args=[str(run_id)], retry=False)
        return True
    except (OperationalError, RedisError, OSError) as exc:
        # The committed queued record is the durable outbox. Beat retries delivery.
        log.warning(
            "diagnostic.publish_failed",
            extra={"execution_id": run_id, "error_category": type(exc).__name__},
        )
        return False


@worker_ready.connect
def worker_started(sender, **_):
    # The worker parent renews this lease even when a diagnostic occupies its only slot.
    token = mark_ready("worker")
    sender.timer.call_repeatedly(10, worker_heartbeat, (token,))
    worker_heartbeat(token)


def worker_heartbeat(token):
    try:
        redis.set(WORKER_KEY, token, ex=SERVICE_TTL)
    except RedisError:
        log.warning("worker.heartbeat_failed")


@app.task(name="careerpilot.diagnose", bind=True, max_retries=config.task_retry_limit)
def diagnose(self, run_id):
    run_id = UUID(run_id)
    try:
        with engine.begin() as db:
            row = (
                db.execute(
                    runs.update()
                    .where(
                        runs.c.id == run_id,
                        runs.c.status == "queued",
                    )
                    .values(status="running", started_at=now())
                    .returning(runs)
                )
                .mappings()
                .one_or_none()
            )
    except sa.exc.OperationalError:
        raise self.retry(
            exc=RuntimeError("Database is unavailable"), countdown=config.task_retry_delay_seconds
        ) from None
    if row is None:
        return
    try:
        result = checks()
        result["worker"] = True
        status = "succeeded" if all(result.values()) else "failed"
    except Exception:  # noqa: BLE001
        result = {"worker": True}
        status = "failed"
    with engine.begin() as db:
        db.execute(
            runs.update()
            .where(runs.c.id == run_id)
            .values(
                status=status,
                result=result,
                completed_at=now(),
                error_summary=None
                if status == "succeeded"
                else "One or more dependency checks failed",
            )
        )
        audit(db, row.correlation_id, f"diagnostic.{status}", "execution", row, run_id)
    log.info(
        f"diagnostic.{status}",
        extra={
            "execution_id": run_id,
            "correlation_id": row.correlation_id,
            "workspace_id": row.workspace_id,
        },
    )


@app.task(name="careerpilot.dispatch")
def dispatch():
    if not config.scheduler_enabled:
        return
    current = now()
    with engine.begin() as db:
        if not db.scalar(sa.text("select pg_try_advisory_xact_lock(913781022)")):
            return
        stale_rows = db.execute(
            runs.update()
            .where(
                runs.c.status == "running",
                runs.c.started_at
                < current - timedelta(seconds=max(config.task_timeout_seconds + 90, 300)),
            )
            .values(
                status="failed", completed_at=current, error_summary="Worker did not finish in time"
            )
            .returning(runs)
        ).mappings()
        for row in stale_rows:
            scheduler_log.warning(
                "scheduler.worker_interrupted",
                extra={
                    "correlation_id": row.correlation_id,
                    "execution_id": row.id,
                    "operation": row.run_type,
                    "error_category": "interrupted",
                },
            )
            audit(db, row.correlation_id, f"{row.run_type}.failed", "execution", row, row.id)
        due = (
            db.execute(
                sa.select(schedules)
                .join(
                    memberships,
                    sa.and_(
                        memberships.c.workspace_id == schedules.c.workspace_id,
                        memberships.c.user_id == schedules.c.user_id,
                    ),
                )
                .join(users, users.c.id == schedules.c.user_id)
                .join(workspaces, workspaces.c.id == schedules.c.workspace_id)
                .outerjoin(
                    settings,
                    sa.and_(
                        settings.c.workspace_id == schedules.c.workspace_id,
                        settings.c.user_id == schedules.c.user_id,
                        settings.c.namespace == "general",
                    ),
                )
                .where(
                    schedules.c.task_type == "diagnostic",
                    schedules.c.enabled,
                    schedules.c.next_execution_at <= current,
                    memberships.c.role == "admin",
                    users.c.status == "active",
                    ~users.c.must_change_password,
                    workspaces.c.status == "active",
                    sa.func.coalesce(settings.c.value["execution_enabled"].as_boolean(), True),
                )
                .order_by(schedules.c.next_execution_at)
                .limit(100)
                .with_for_update(of=schedules)
            )
            .mappings()
            .all()
        )
        for schedule in due:
            run_id = queue(db, schedule, uuid4(), "scheduled", schedule)
            values = {
                "next_execution_at": current
                + timedelta(minutes=schedule.configuration["interval_minutes"]),
                "updated_at": current,
            }
            if run_id:
                values["last_execution_at"] = current
            db.execute(schedules.update().where(schedules.c.id == schedule.id).values(**values))
        queued = db.execute(
            sa.select(runs.c.id, runs.c.run_type)
            .where(
                runs.c.status == "queued",
                runs.c.run_type.not_in(("job-discovery", "job-assessment", "document-preparation")),
            )
            .order_by(runs.c.created_at)
            .limit(100)
        ).all()
    from app.candidate_jobs import publish

    for run_id, run_type in queued:
        if run_type == "diagnostic":
            send(run_id)
        else:
            publish(run_id)

    from app.agent_service import dispatch as dispatch_agents
    from app.discovery import dispatch_due, outbox

    dispatch_agents()
    dispatch_due()
    from app.gmail import dispatch_mail

    dispatch_mail()
    outbox()

    from app.assessment_worker import outbox as assessment_outbox

    assessment_outbox()
    from app.document_worker import outbox as document_outbox

    document_outbox()
    from app.application_worker import outbox as application_outbox

    application_outbox()

    from app.telegram_delivery import dispatch as dispatch_notifications

    dispatch_notifications()
