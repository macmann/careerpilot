"""Owner-scoped documents, local processing and evidence review."""

from typing import Annotated
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from app.candidate import VERIFIED, bump_facts, candidate, scope, validated
from app.candidate_jobs import enqueue
from app.candidate_schemas import FACTS
from app.db import audit, engine, now, owned
from app.document_extract import IMAGE_FORMATS
from app.library_models import fact_evidence, library_documents, package_support
from app.library_processing import EXTRACTION, LOCAL
from app.library_schema import Category, Metadata, Processing, Review
from app.library_store import document_row, original, view
from app.models import ai_jobs, ai_usage, facts, files, runs
from app.security import DB, Actor, rate_limit
from app.storage import storage

router = APIRouter(prefix="/profile/documents")
docs = library_documents
evidence = fact_evidence


def change_readiness(db, owner, sections):
    from app.assessment_store import recalculate_recent

    for section in sorted(sections):
        bump_facts(db, owner, section)
    if sections:
        recalculate_recent(db, owner)


def ensure_idle(db, row):
    state = db.scalar(sa.select(runs.c.status).where(runs.c.id == row.run_id))
    if state in {"queued", "running"}:
        raise HTTPException(409, "Wait for processing to finish or cancel the queued job")


def archive_row(db, owner, row):
    ensure_idle(db, row)
    db.execute(docs.update().where(docs.c.id == row.id).values(archived_at=now(), updated_at=now()))
    sections = set(
        db.scalars(
            sa.select(evidence.c.section).where(
                evidence.c.candidate_id == owner,
                evidence.c.document_id == row.id,
                evidence.c.status == "verified",
            )
        )
    )
    change_readiness(db, owner, sections)


@router.get("/statistics")
def statistics(actor: Actor, db: DB):
    owner = candidate(db, actor)
    total, archived = db.execute(
        sa.select(
            sa.func.count(),
            sa.func.count().filter(docs.c.archived_at.is_not(None)),
        )
        .select_from(docs)
        .where(scope(docs, owner))
    ).one()
    pending = db.scalar(
        sa.select(sa.func.count())
        .select_from(evidence)
        .join(
            docs,
            docs.c.id == evidence.c.document_id,
        )
        .where(
            scope(evidence, owner),
            docs.c.archived_at.is_(None),
            evidence.c.status.in_(("pending", "deferred", "reconfirm")),
        )
    )
    return {"active": total - archived, "archived": archived, "pending": pending}


@router.get("")
def list_documents(
    actor: Actor,
    db: DB,
    q: Annotated[str, Query(max_length=100)] = "",
    category: Category | None = None,
    archived: bool = False,
    pending: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    owner = candidate(db, actor)
    query = (
        sa.select(docs)
        .join(files, files.c.id == docs.c.file_id)
        .where(
            scope(docs, owner),
            owned(files, actor, "owner_user_id"),
            docs.c.archived_at.is_not(None) if archived else docs.c.archived_at.is_(None),
        )
    )
    if pending:
        query = query.where(
            sa.exists(
                sa.select(evidence.c.id).where(
                    evidence.c.document_id == docs.c.id,
                    scope(evidence, owner),
                    evidence.c.status.in_(("pending", "deferred", "reconfirm")),
                )
            )
        )
    if category:
        query = query.where(docs.c.category == category)
    if q.strip():
        query = query.where(
            sa.or_(
                docs.c.title.icontains(q, autoescape=True),
                files.c.original_filename.icontains(q, autoescape=True),
                docs.c.details["issuer"].as_string().icontains(q, autoescape=True),
            )
        )
    return [
        view(db, actor, row)
        for row in db.execute(
            query.order_by(docs.c.created_at.desc(), docs.c.id.desc()).limit(50).offset(offset)
        ).mappings()
    ]


@router.post("", status_code=201)
def upload(
    request: Request,
    actor: Actor,
    file: Annotated[UploadFile, File()],
    category: Annotated[Category, Form()] = "other",
    replaces_id: Annotated[UUID | None, Form()] = None,
):
    rate_limit(f"library-upload:{actor.user_id}", 40, 3600)
    meta = storage.save(file, supporting=True)
    keep_file = False
    try:
        with engine.begin() as db:
            owner = candidate(db, actor, lock=True, create=True)
            older = document_row(db, owner, replaces_id, lock=True) if replaces_id else None
            if older and (older.archived_at or older.category != category):
                raise HTTPException(409, "Choose an active version in the same category")
            duplicate = db.scalar(
                sa.select(docs.c.id)
                .join(files, files.c.id == docs.c.file_id)
                .where(
                    scope(docs, owner),
                    owned(files, actor, "owner_user_id"),
                    docs.c.archived_at.is_(None),
                    files.c.checksum == meta["checksum"],
                )
                .limit(1)
            )
            if duplicate:
                if replaces_id:
                    raise HTTPException(409, "This file is already in your active library")
                return {"id": duplicate, "duplicate": True}
            file_id = db.scalar(
                files.insert()
                .values(
                    workspace_id=actor.workspace_id,
                    owner_user_id=actor.user_id,
                    **meta,
                )
                .returning(files.c.id)
            )
            identifier = db.scalar(
                docs.insert()
                .values(
                    candidate_id=owner,
                    file_id=file_id,
                    title=meta["original_filename"],
                    category=category,
                    details={},
                    replaces_id=replaces_id,
                    version=older.version + 1 if older else 1,
                )
                .returning(docs.c.id)
            )
            if older:
                archive_row(db, owner, older)
            audit(db, request.state.correlation, "library.uploaded", "document", actor, identifier)
        keep_file = True
        return {"id": identifier, "duplicate": False}
    finally:
        if not keep_file:
            storage.remove(meta["storage_key"])


def candidates_for(db, owner, section, value):
    fields = {
        "employment": ("employer",),
        "education": ("institution", "qualification"),
        "certifications": ("name",),
        "skills": ("name",),
        "languages": ("name",),
        "projects": ("name",),
        "achievements": ("name",),
    }[section]
    query = sa.select(facts).where(
        scope(facts, owner), facts.c.section == section, facts.c.status.in_(VERIFIED)
    )
    for field in fields:
        val = value.get(field)
        if not isinstance(val, str):
            return []
        query = query.where(
            sa.func.lower(sa.func.btrim(facts.c.value[field].as_string())) == val.strip().lower()
        )
    return (
        db.execute(query.order_by(facts.c.verified_at.desc(), facts.c.id).limit(30))
        .mappings()
        .all()
    )


@router.get("/{identifier}")
def details(identifier: UUID, actor: Actor, db: DB):
    owner = candidate(db, actor)
    row = document_row(db, owner, identifier)
    proposals = db.execute(
        sa.select(evidence)
        .where(
            scope(evidence, owner),
            evidence.c.document_id == row.id,
            evidence.c.status != "superseded",
        )
        .order_by(evidence.c.created_at.desc(), evidence.c.id)
        .limit(100)
    ).mappings()
    usage = (
        db.execute(
            sa.select(
                sa.func.count().label("calls"),
                sa.func.sum(ai_usage.c.estimated_cost).label("estimated_cost_usd"),
                sa.func.sum(ai_usage.c.usage["total_tokens"].as_integer()).label("tokens"),
            ).where(
                scope(ai_usage, owner),
                ai_usage.c.execution_id.in_(
                    sa.select(ai_jobs.c.execution_id).where(
                        scope(ai_jobs, owner),
                        ai_jobs.c.context["document_id"].as_string() == str(row.id),
                    )
                ),
            )
        )
        .mappings()
        .one()
    )
    replacement = db.scalar(
        sa.select(docs.c.id).where(scope(docs, owner), docs.c.replaces_id == row.id)
    )
    return {
        **view(db, actor, row),
        "replacement_id": replacement,
        "ai_usage": dict(usage),
        "proposals": [
            {
                **dict(item),
                "matches": [
                    {"id": fact.id, "value": fact.value, "conflict": fact.value != item.proposed}
                    for fact in candidates_for(db, owner, item.section, item.proposed)
                ]
                if item.status in {"pending", "deferred", "reconfirm"}
                else [],
            }
            for item in proposals
        ],
    }


@router.get("/{identifier}/text")
def text_preview(identifier: UUID, actor: Actor, db: DB):
    row = document_row(db, candidate(db, actor), identifier)
    original(db, actor, row)
    return {"pages": (row.extracted or {}).get("pages", [])}


@router.get("/{identifier}/download")
def download(identifier: UUID, actor: Actor, db: DB, preview: bool = False):
    row = document_row(db, candidate(db, actor), identifier)
    file = original(db, actor, row)
    response = storage.download(file.storage_key, file.original_filename, file.mime_type)
    response.headers["Cache-Control"] = "private, no-store"
    if preview:
        if file.mime_type not in IMAGE_FORMATS or not isinstance(response, FileResponse):
            raise HTTPException(415, "Use the extracted text preview for this document")
        response.headers["Content-Disposition"] = "inline"
        response.headers["Content-Security-Policy"] = "sandbox; default-src 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@router.put("/{identifier}")
def metadata(identifier: UUID, data: Metadata, actor: Actor, db: DB, request: Request):
    row = document_row(db, candidate(db, actor, lock=True), identifier, lock=True)
    ensure_idle(db, row)
    if row.archived_at:
        raise HTTPException(409, "Archived documents are read-only")
    db.execute(
        docs.update()
        .where(docs.c.id == row.id)
        .values(
            title=data.title,
            category=data.category,
            details=data.model_dump(mode="json", exclude={"title", "category"}),
            updated_at=now(),
        )
    )
    audit(db, request.state.correlation, "library.metadata_updated", "document", actor, row.id)
    return {"id": row.id}


@router.post("/{identifier}/process", status_code=202)
def process(identifier: UUID, data: Processing, actor: Actor, request: Request):
    if data.use_ai and not data.consent:
        raise HTTPException(
            422, "Confirm permission to send bounded document text to the platform AI provider"
        )
    return enqueue(
        EXTRACTION if data.use_ai else LOCAL,
        actor,
        request.state.correlation,
        force=data.force,
        document_id=identifier,
    )


@router.post("/{identifier}/cancel")
def cancel(identifier: UUID, actor: Actor, db: DB, request: Request):
    row = document_row(db, candidate(db, actor, lock=True), identifier, lock=True)
    changed = db.execute(
        runs.update()
        .where(
            runs.c.id == row.run_id,
            owned(runs, actor),
            runs.c.status == "queued",
        )
        .values(status="failed", error_summary="Cancelled by candidate", completed_at=now())
    ).rowcount
    if not changed:
        raise HTTPException(409, "Only queued document processing can be cancelled")
    audit(db, request.state.correlation, "library.processing_cancelled", "document", actor, row.id)
    return {"id": row.id}


@router.post("/{identifier}/archive")
def archive(identifier: UUID, actor: Actor, db: DB, request: Request):
    owner = candidate(db, actor, lock=True)
    row = document_row(db, owner, identifier, lock=True)
    if not row.archived_at:
        archive_row(db, owner, row)
        audit(db, request.state.correlation, "library.archived", "document", actor, row.id)
    return {"id": row.id}


@router.delete("/{identifier}", status_code=204)
def delete(identifier: UUID, actor: Actor, request: Request):
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        row = document_row(db, owner, identifier, lock=True)
        ensure_idle(db, row)
        file = original(db, actor, row, lock=True)
        protected = db.scalar(
            sa.select(
                sa.or_(
                    sa.exists(
                        sa.select(evidence.c.id).where(
                            evidence.c.document_id == row.id, evidence.c.fact_id.is_not(None)
                        )
                    ),
                    sa.exists(
                        sa.select(package_support.c.id).where(
                            scope(package_support, owner),
                            package_support.c.entries.contains([{"id": str(row.id)}]),
                            package_support.c.approved_at.is_not(None),
                        )
                    ),
                    sa.exists(sa.select(docs.c.id).where(docs.c.replaces_id == row.id)),
                )
            )
        )
        if protected:
            raise HTTPException(
                409,
                "This document has historical references. Archive it to preserve evidence and approvals",
            )
        db.execute(
            evidence.delete().where(scope(evidence, owner), evidence.c.document_id == row.id)
        )
        db.execute(docs.delete().where(docs.c.id == row.id))
        db.execute(files.delete().where(files.c.id == file.id))
        audit(db, request.state.correlation, "library.deleted", "document", actor, row.id)
    storage.remove(file.storage_key)


@router.post("/{identifier}/evidence/{proposal_id}")
def review(
    identifier: UUID, proposal_id: UUID, data: Review, actor: Actor, db: DB, request: Request
):
    owner = candidate(db, actor, lock=True)
    row = document_row(db, owner, identifier, lock=True)
    if row.archived_at:
        raise HTTPException(409, "Archived evidence cannot be verified")
    ensure_idle(db, row)
    item = (
        db.execute(
            sa.select(evidence)
            .where(
                scope(evidence, owner),
                evidence.c.document_id == row.id,
                evidence.c.id == proposal_id,
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if not item:
        raise HTTPException(404, "Evidence proposal not found")
    if item.status not in {"pending", "deferred", "reconfirm"}:
        raise HTTPException(409, "This proposal has already been reviewed")
    changes = {"status": "deferred" if data.decision == "defer" else "rejected"}
    if data.decision in {"accept", "link"}:
        proposed = validated(
            FACTS[item.section], data.value if data.value is not None else item.proposed
        )
        matches = candidates_for(db, owner, item.section, proposed)
        matched = next((fact for fact in matches if fact.value == proposed), None)
        if data.decision == "link" and not data.fact_id:
            raise HTTPException(422, "Choose the verified profile fact to link")
        if data.fact_id:
            target = (
                db.execute(
                    sa.select(facts).where(
                        scope(facts, owner),
                        facts.c.id == data.fact_id,
                        facts.c.section == item.section,
                        facts.c.status.in_(VERIFIED),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if not target:
                raise HTTPException(404, "Verified candidate fact not found")
            if target.value != proposed:
                raise HTTPException(
                    409, "Correct the proposal to match the verified fact before linking"
                )
            matched = target
        if not matched and matches and not data.acknowledge_conflict:
            raise HTTPException(
                409, "Review the different existing fact and confirm this is a distinct record"
            )
        fact_id = (
            matched.id
            if matched
            else db.scalar(
                facts.insert()
                .values(
                    candidate_id=owner,
                    section=item.section,
                    value=proposed,
                    status="verified",
                    execution_id=item.execution_id,
                    verified_at=now(),
                )
                .returning(facts.c.id)
            )
        )
        changes.update(status="verified", fact_id=fact_id, reviewed=proposed, verified_at=now())
    db.execute(evidence.update().where(evidence.c.id == item.id).values(**changes))
    if changes["status"] == "verified":
        change_readiness(db, owner, {item.section})
    audit(
        db,
        request.state.correlation,
        f"library.evidence_{changes['status']}",
        "document",
        actor,
        row.id,
    )
    return {"id": item.id, **changes}
