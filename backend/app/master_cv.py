from typing import Annotated
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile

from app.candidate import candidate, scope, version
from app.db import audit, engine, now, owned
from app.models import ai_jobs, cv_versions, facts, files, runs
from app.security import DB, Actor, rate_limit
from app.storage import storage

router = APIRouter(prefix="/profile/cv")


def cv_record(db, owner, cv_id):
    row = (
        db.execute(
            sa.select(cv_versions).where(
                scope(cv_versions, owner),
                cv_versions.c.id == cv_id,
                cv_versions.c.deleted_at.is_(None),
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Master CV not found")
    return row


@router.get("/versions")
def list_versions(
    actor: Actor, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    owner = candidate(db, actor)
    return [
        dict(row)
        for row in db.execute(
            sa.select(
                cv_versions.c.id,
                cv_versions.c.file_id,
                cv_versions.c.filename,
                cv_versions.c.checksum,
                cv_versions.c.active,
                cv_versions.c.created_at,
                cv_versions.c.extracted_text.is_not(None).label("extracted"),
            )
            .where(scope(cv_versions, owner), cv_versions.c.deleted_at.is_(None))
            .order_by(
                cv_versions.c.created_at.desc(),
                cv_versions.c.id,
            )
            .limit(limit)
            .offset(offset)
        ).mappings()
    ]


@router.post("", status_code=201)
def upload(request: Request, actor: Actor, file: Annotated[UploadFile, File()]):
    rate_limit(f"cv-upload:{actor.user_id}", 20, 3600)
    meta = storage.save(file, master_cv=True)
    try:
        with engine.begin() as db:
            owner = candidate(db, actor, lock=True, create=True)
            file_id = db.scalar(
                files.insert()
                .values(
                    workspace_id=actor.workspace_id,
                    owner_user_id=actor.user_id,
                    **meta,
                )
                .returning(files.c.id)
            )
            active = not db.scalar(
                sa.select(cv_versions.c.id).where(
                    scope(cv_versions, owner),
                    cv_versions.c.active,
                )
            )
            cv_id = db.scalar(
                cv_versions.insert()
                .values(
                    candidate_id=owner,
                    file_id=file_id,
                    filename=meta["original_filename"],
                    checksum=meta["checksum"],
                    active=active,
                )
                .returning(cv_versions.c.id)
            )
            if active:
                version(db, owner, "active-master-cv", {"id": str(cv_id)})
            audit(db, request.state.correlation, "cv.uploaded", "master_cv", actor, cv_id)
    except Exception:
        storage.remove(meta["storage_key"])
        raise
    return {"id": cv_id, "active": active}


@router.post("/{cv_id}/activate")
def activate(cv_id: UUID, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    row = cv_record(db, owner, cv_id)
    if not row.active:
        db.execute(
            cv_versions.update()
            .where(
                scope(cv_versions, owner),
                cv_versions.c.active,
            )
            .values(active=False)
        )
        db.execute(cv_versions.update().where(cv_versions.c.id == cv_id).values(active=True))
        number = version(db, owner, "active-master-cv", {"id": str(cv_id)})
        audit(
            db,
            request.state.correlation,
            "cv.activated",
            "master_cv",
            actor,
            cv_id,
            {"version": number},
        )
    return {"id": row.id, "active": True}


@router.delete("/{cv_id}", status_code=204)
def delete(cv_id: UUID, request: Request, actor: Actor):
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        row = cv_record(db, owner, cv_id)
        if row.active:
            raise HTTPException(409, "Activate a replacement CV before deleting this version")
        inflight = db.scalar(
            sa.select(ai_jobs.c.id)
            .join(runs)
            .where(
                ai_jobs.c.cv_id == cv_id,
                runs.c.status.in_(("queued", "running")),
            )
            .limit(1)
        )
        if inflight:
            raise HTTPException(409, "Wait for CV processing to finish")
        key = db.scalar(
            sa.select(files.c.storage_key).where(
                owned(files, actor, "owner_user_id"),
                files.c.id == row.file_id,
            )
        )
        db.execute(
            cv_versions.update()
            .where(cv_versions.c.id == cv_id)
            .values(
                file_id=None,
                extracted_text=None,
                deleted_at=now(),
            )
        )
        db.execute(
            facts.update()
            .where(facts.c.cv_id == cv_id)
            .values(
                evidence=None,
                status=sa.case((facts.c.status == "pending", "superseded"), else_=facts.c.status),
            )
        )
        db.execute(files.delete().where(files.c.id == row.file_id))
        audit(db, request.state.correlation, "cv.deleted", "master_cv", actor, cv_id)
    if key:
        storage.remove(key)
