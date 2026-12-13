"""Candidate library ownership, lifecycle and evidence queries."""

from datetime import UTC, datetime

import sqlalchemy as sa
from fastapi import HTTPException

from app.db import owned
from app.library_models import fact_evidence, library_documents
from app.models import facts, files, runs


def document_row(db, owner, identifier, *, lock=False):
    query = sa.select(library_documents).where(
        library_documents.c.id == identifier,
        library_documents.c.candidate_id == owner,
    )
    row = db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "Candidate document not found")
    return row


def original(db, actor, row, *, lock=False):
    query = sa.select(files).where(files.c.id == row.file_id, owned(files, actor, "owner_user_id"))
    result = db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    if not result:
        raise HTTPException(404, "The original document is unavailable")
    return result


def view(db, actor, row):
    file = original(db, actor, row)
    progress = db.execute(
        sa.select(runs.c.status, runs.c.error_summary).where(
            runs.c.id == row.run_id,
            owned(runs, actor),
        )
    ).one_or_none()
    counts = dict(
        db.execute(
            sa.select(fact_evidence.c.status, sa.func.count())
            .where(
                fact_evidence.c.document_id == row.id,
                fact_evidence.c.candidate_id == row.candidate_id,
            )
            .group_by(fact_evidence.c.status)
        ).all()
    )
    unresolved = counts.get("pending", 0) + counts.get("deferred", 0) + counts.get("reconfirm", 0)
    verified = counts.get("verified", 0)
    state = (
        "archived"
        if row.archived_at
        else {
            "running": "processing",
            "queued": "queued",
            "failed": "failed",
            "cancelled": "cancelled",
        }[progress.status]
        if progress and progress.status in {"running", "queued", "failed", "cancelled"}
        else "partially_verified"
        if unresolved and verified
        else "awaiting_verification"
        if unresolved
        else "verified"
        if verified
        else "extracted"
        if row.extracted
        else "uploaded"
    )
    if state == "failed" and progress.error_summary == "Cancelled by candidate":
        state = "cancelled"
    return {
        "id": row.id,
        "candidate_id": row.candidate_id,
        "workspace_id": file.workspace_id,
        "category": row.category,
        "title": row.title,
        **row.details,
        "filename": file.original_filename,
        "mime_type": file.mime_type,
        "size": file.size,
        "checksum": file.checksum,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "version": row.version,
        "replaces_id": row.replaces_id,
        "archived_at": row.archived_at,
        "status": state,
        "verification": {"pending": unresolved, "verified": verified},
        "quality": row.extracted.get("quality") if row.extracted else None,
        "suggested_metadata": row.extracted.get("classification") if row.extracted else None,
        "error": progress.error_summary if progress else None,
    }


def evidence_reconfirmation():
    related = sa.and_(
        fact_evidence.c.fact_id == facts.c.id,
        fact_evidence.c.candidate_id == facts.c.candidate_id,
        fact_evidence.c.status.in_(("verified", "reconfirm")),
    )
    live = (
        sa.select(fact_evidence.c.id)
        .join(
            library_documents,
            library_documents.c.id == fact_evidence.c.document_id,
        )
        .where(
            related,
            fact_evidence.c.status == "verified",
            library_documents.c.file_id.is_not(None),
            library_documents.c.archived_at.is_(None),
        )
    )
    return sa.and_(sa.exists(sa.select(fact_evidence.c.id).where(related)), ~sa.exists(live))


def evidence_links(db, owner, fact_ids):
    result = {}
    if not fact_ids:
        return result
    for row in db.execute(
        sa.select(
            fact_evidence.c.fact_id,
            fact_evidence.c.document_id,
            fact_evidence.c.page,
            library_documents.c.title,
        )
        .join(library_documents, library_documents.c.id == fact_evidence.c.document_id)
        .where(
            fact_evidence.c.candidate_id == owner,
            fact_evidence.c.fact_id.in_(fact_ids),
            fact_evidence.c.status == "verified",
            library_documents.c.archived_at.is_(None),
            library_documents.c.file_id.is_not(None),
        )
        .order_by(fact_evidence.c.created_at, fact_evidence.c.id)
    ).mappings():
        result.setdefault(str(row.fact_id), []).append(
            {
                "document_id": str(row.document_id),
                "title": row.title,
                "page": row.page,
            }
        )
    return result


def expired_fact(section, value, today=None):
    if section not in {"certifications", "languages"}:
        return False
    if value.get("status") == "expired":
        return True
    expiry = value.get("expires")
    if not expiry:
        return False
    today = today or datetime.now(UTC).date().isoformat()
    # Partial dates stay current through the end of their stated month or year.
    return today[: len(expiry)] > expiry
