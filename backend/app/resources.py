from datetime import timedelta
from typing import Annotated
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, File, HTTPException, Query, Request, Response, UploadFile
from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert

from app.db import audit, config, engine, now, owned, redis
from app.models import audit_events, credentials, files, profiles, runs, schedules, settings
from app.operations import checks, queue, send
from app.schemas import (
    AuditView,
    Credential,
    CredentialReceipt,
    CredentialView,
    FileView,
    Profile,
    ResourceId,
    RunReceipt,
    RunView,
    Schedule,
    ScheduleView,
    Settings,
    WorkspaceView,
)
from app.security import DB, Actor, PlatformAdmin
from app.storage import storage
from app.vault import cipher

router = APIRouter()
PROVIDERS = {"openai-compatible", "gmail", "microsoft-graph", "telegram"}


def listing(db, table, condition, limit, offset, excluded=()):
    columns = [column for column in table.c if column.name not in excluded]
    return list(
        db.execute(
            sa.select(*columns)
            .where(condition)
            .order_by(
                table.c.created_at.desc(),
                table.c.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).mappings()
    )


def save(db, table, actor, values, *unique, owner="user_id"):
    cmd = insert(table).values(workspace_id=actor.workspace_id, **{owner: actor.user_id}, **values)
    return db.scalar(
        cmd.on_conflict_do_update(
            index_elements=["workspace_id", owner, *unique],
            set_=values,
        ).returning(table.c.id)
    )


def read_settings(db, actor):
    value = db.scalar(
        sa.select(settings.c.value).where(owned(settings, actor), settings.c.namespace == "general")
    )
    return (
        Settings.model_validate(value)
        if value
        else Settings(timezone=config.default_timezone, locale="en")
    )


@router.get("/workspaces", response_model=list[WorkspaceView])
def workspace(actor: Actor):
    return [{"id": actor.workspace_id, "name": actor.workspace_name, "role": actor.role}]


@router.get("/profile")
def read_profile(actor: Actor, db: DB) -> Profile | None:
    result = (
        db.execute(
            sa.select(*(profiles.c[name] for name in Profile.model_fields)).where(
                owned(profiles, actor, "owner_user_id")
            )
        )
        .mappings()
        .one_or_none()
    )
    return Profile.model_validate(dict(result)) if result else None


@router.put("/profile")
def update_profile(data: Profile, request: Request, actor: Actor, db: DB) -> Profile:
    record = save(
        db,
        profiles,
        actor,
        {
            **data.model_dump(),
            "status": "active",
            "updated_at": now(),
        },
        owner="owner_user_id",
    )
    audit(db, request.state.correlation, "profile.updated", "profile", actor, record)
    return data


@router.get("/settings")
def get_settings(actor: Actor, db: DB) -> Settings:
    return read_settings(db, actor)


@router.put("/settings")
def update_settings(data: Settings, request: Request, actor: Actor, db: DB) -> Settings:
    existing = read_settings(db, actor)
    if not actor.platform_admin:
        data = data.model_copy(
            update={
                "diagnostic_interval_minutes": existing.diagnostic_interval_minutes,
                "execution_enabled": existing.execution_enabled,
            }
        )
    cmd = insert(settings).values(
        workspace_id=actor.workspace_id,
        user_id=actor.user_id,
        namespace="general",
        version=1,
        value=data.model_dump(),
    )
    record = db.scalar(
        cmd.on_conflict_do_update(
            index_elements=["workspace_id", "user_id", "namespace"],
            set_={"value": data.model_dump(), "updated_at": now()},
        ).returning(settings.c.id)
    )
    if (
        data.diagnostic_interval_minutes != existing.diagnostic_interval_minutes
        or data.timezone != existing.timezone
    ):
        db.execute(
            schedules.update()
            .where(owned(schedules, actor), schedules.c.task_type == "diagnostic")
            .values(
                configuration={"interval_minutes": data.diagnostic_interval_minutes},
                timezone=data.timezone,
                next_execution_at=sa.case(
                    (
                        schedules.c.enabled,
                        now() + timedelta(minutes=data.diagnostic_interval_minutes),
                    ),
                    else_=None,
                ),
                updated_at=now(),
            )
        )
    audit(db, request.state.correlation, "settings.updated", "settings", actor, record)
    return data


@router.get("/credentials", response_model=list[CredentialView])
def list_credentials(
    actor: Actor, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return [
        {**row, "masked": "••••••••"}
        for row in listing(
            db,
            credentials,
            sa.and_(
                owned(credentials, actor, "owner_user_id"),
                credentials.c.provider.not_in(("candidate-ai", "personal-openai")),
            ),
            limit,
            offset,
            ("encrypted_payload",),
        )
    ]


def provider_guard(provider):
    if provider not in PROVIDERS:
        raise HTTPException(404, "Unsupported provider")


@router.put("/credentials/{provider}", response_model=CredentialReceipt)
def replace_credential(
    provider: str, data: Credential, request: Request, actor: PlatformAdmin, db: DB
):
    provider_guard(provider)
    cmd = insert(credentials).values(
        workspace_id=actor.workspace_id,
        owner_user_id=actor.user_id,
        provider=provider,
        credential_type="secret",
        status="stored",
        encrypted_payload=cipher.encrypt(data.secret.get_secret_value()),
    )
    record = db.scalar(
        cmd.on_conflict_do_update(
            index_elements=["workspace_id", "owner_user_id", "provider", "credential_type"],
            set_={"encrypted_payload": cmd.excluded.encrypted_payload, "updated_at": now()},
        ).returning(credentials.c.id)
    )
    audit(db, request.state.correlation, "credential.replaced", "credential", actor, record)
    return {"id": record, "provider": provider, "masked": "••••••••"}


@router.delete("/credentials/{provider}", status_code=204)
def delete_credential(provider: str, request: Request, actor: PlatformAdmin, db: DB):
    provider_guard(provider)
    record = db.scalar(
        credentials.delete()
        .where(
            owned(credentials, actor, "owner_user_id"),
            credentials.c.provider == provider,
        )
        .returning(credentials.c.id)
    )
    if not record:
        raise HTTPException(404, "Credential not found")
    audit(db, request.state.correlation, "credential.deleted", "credential", actor, record)


@router.get("/files", response_model=list[FileView])
def list_files(
    actor: Actor, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return listing(
        db,
        files,
        sa.and_(owned(files, actor, "owner_user_id"), files.c.category != "prepared_document"),
        limit,
        offset,
        ("storage_key",),
    )


@router.post("/files", status_code=201, response_model=ResourceId)
def upload(request: Request, actor: Actor, file: Annotated[UploadFile, File()]):
    metadata = storage.save(file)
    try:
        with engine.begin() as db:
            record = db.scalar(
                files.insert()
                .values(
                    workspace_id=actor.workspace_id,
                    owner_user_id=actor.user_id,
                    **metadata,
                )
                .returning(files.c.id)
            )
            audit(db, request.state.correlation, "file.uploaded", "file", actor, record)
    except Exception:
        storage.remove(metadata["storage_key"])
        raise
    return {"id": record}


def file_record(db, actor, file_id, lock=False):
    query = sa.select(files).where(owned(files, actor, "owner_user_id"), files.c.id == file_id)
    row = db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "File not found")
    return row


@router.get("/files/{file_id}")
def download(file_id: UUID, actor: Actor, db: DB):
    row = file_record(db, actor, file_id)
    if row.category == "prepared_document":
        raise HTTPException(404, "Use the prepared document version download")
    return storage.download(row.storage_key, row.original_filename, row.mime_type)


@router.delete("/files/{file_id}", status_code=204)
def delete_file(file_id: UUID, request: Request, actor: Actor):
    with engine.begin() as db:
        row = file_record(db, actor, file_id, lock=True)
        if row.category == "prepared_document":
            raise HTTPException(409, "Prepared document versions are immutable")
        if row.category == "master_cv":
            raise HTTPException(409, "Manage master CVs from Candidate Profile")
        from app.library_models import library_documents

        if db.scalar(
            sa.select(library_documents.c.id).where(library_documents.c.file_id == file_id)
        ):
            raise HTTPException(409, "Manage this file from Candidate Profile → Documents")
        db.execute(files.delete().where(files.c.id == file_id))
        audit(db, request.state.correlation, "file.deleted", "file", actor, file_id)
    storage.remove(row.storage_key)


@router.get("/executions", response_model=list[RunView])
def list_executions(
    actor: Actor, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return listing(db, runs, owned(runs, actor), limit, offset)


@router.get("/executions/{run_id}", response_model=RunView)
def get_execution(run_id: UUID, actor: Actor, db: DB):
    run = (
        db.execute(sa.select(runs).where(owned(runs, actor), runs.c.id == run_id))
        .mappings()
        .one_or_none()
    )
    if run is None:
        raise HTTPException(404, "Execution not found")
    return run


@router.get("/audit-events", response_model=list[AuditView])
def list_audits(
    actor: PlatformAdmin, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return listing(
        db, audit_events, audit_events.c.workspace_id == actor.workspace_id, limit, offset
    )


@router.get("/schedules")
def get_schedule(actor: PlatformAdmin, db: DB) -> ScheduleView:
    row = (
        db.execute(
            sa.select(schedules).where(
                owned(schedules, actor), schedules.c.task_type == "diagnostic"
            )
        )
        .mappings()
        .one_or_none()
    )
    value = read_settings(db, actor)
    return ScheduleView(
        next_execution_at=row.next_execution_at if row else None,
        last_execution_at=row.last_execution_at if row else None,
        enabled=row.enabled if row else False,
        timezone=row.timezone if row else value.timezone,
        interval_minutes=row.configuration["interval_minutes"]
        if row
        else value.diagnostic_interval_minutes,
    )


@router.put("/schedules")
def update_schedule(data: Schedule, request: Request, actor: PlatformAdmin, db: DB) -> Schedule:
    record = save(
        db,
        schedules,
        actor,
        {
            "task_type": "diagnostic",
            "configuration": {"interval_minutes": data.interval_minutes},
            "enabled": data.enabled,
            "timezone": data.timezone,
            "updated_at": now(),
            "next_execution_at": now() + timedelta(minutes=data.interval_minutes)
            if data.enabled
            else None,
        },
        "task_type",
    )
    audit(db, request.state.correlation, "schedule.updated", "schedule", actor, record)
    return data


@router.post("/admin/diagnostics", status_code=202, response_model=RunReceipt)
def diagnostics(request: Request, actor: PlatformAdmin):
    with engine.begin() as db:
        if not read_settings(db, actor).execution_enabled:
            raise HTTPException(409, "Enable execution in Agent Settings first")
        record = queue(db, actor, request.state.correlation, "manual")
        if not record:
            raise HTTPException(409, "A diagnostic is already queued or running")
    if not send(record) and not config.scheduler_enabled:
        with engine.begin() as db:
            db.execute(
                runs.update()
                .where(runs.c.id == record, runs.c.status == "queued")
                .values(
                    status="failed",
                    completed_at=now(),
                    error_summary="The task broker is unavailable",
                )
            )
            audit(db, request.state.correlation, "diagnostic.failed", "execution", actor, record)
        raise HTTPException(503, "The task broker is unavailable")
    return {"id": record, "status": "queued"}


def component_status():
    values = checks()
    values["worker"] = False
    values["scheduler"] = False if config.scheduler_enabled else None
    if values["redis"]:
        try:
            values["worker"] = bool(redis.exists("careerpilot:worker"))
            if config.scheduler_enabled:
                values["scheduler"] = bool(redis.exists("careerpilot:scheduler"))
        except RedisError:
            pass
    return values


@router.get("/status", response_model=dict[str, bool | None])
def status(actor: Actor):
    values = component_status()
    return {name: values[name] for name in ("backend", "worker", "scheduler")}


@router.get("/admin/system", response_model=dict[str, bool | None])
def system(actor: PlatformAdmin):
    return component_status()


@router.get("/health/live", include_in_schema=False)
def live():
    return {"status": "ok"}


@router.get("/health/ready", include_in_schema=False)
def ready(response: Response):
    available = all(checks().values())
    response.status_code = 200 if available else 503
    return {"status": "ready" if available else "unavailable"}
