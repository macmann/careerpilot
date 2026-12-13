"""Private preparation, review, download and package handoff endpoints."""

from io import BytesIO
from typing import Literal
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request

from app.assessment_api import qualified_jobs
from app.candidate import candidate, configuration, scope, snapshot, version
from app.candidate_schemas import Documents
from app.cv_text import extract
from app.db import audit, config, engine, now
from app.document_content import checked_selection, current_inputs, eligible_catalog, package_key
from app.document_models import (
    document_approvals,
    document_contents,
    document_runs,
    document_versions,
    packages,
)
from app.document_render import TEMPLATES
from app.document_schemas import (
    Approval,
    DocumentEdit,
    DocumentPreparation,
    FileFormat,
    WritingStyle,
)
from app.document_store import (
    approval,
    current_package,
    file_integrity,
    file_row,
    owned_row,
    package_view,
)
from app.document_worker import enqueue, publish
from app.job_models import listings
from app.job_store import record
from app.models import ai_usage, cv_versions, runs
from app.security import DB, Actor, rate_limit
from app.storage import storage

router = APIRouter()


@router.get("/documents/templates")
def templates(actor: Actor):
    return TEMPLATES


@router.get("/documents/writing-style")
def writing_style(actor: Actor, db: DB):
    row = snapshot(db, candidate(db, actor), "writing-style")
    return WritingStyle.model_validate(row.value) if row else WritingStyle()


@router.put("/documents/writing-style")
def save_style(data: WritingStyle, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True, create=True)
    number = version(db, owner, "writing-style", data.model_dump(mode="json"))
    audit(
        db,
        request.state.correlation,
        "documents.style_changed",
        "candidate",
        actor,
        owner,
        {"version": number},
    )
    return data


def schedule(identifier):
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


def queue_preparation(data, request, actor, job_id=None):
    rate_limit(f"documents:{actor.user_id}", 30, 3600)
    options = data.model_dump(mode="json", exclude={"job_ids"})
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        if not owner:
            raise HTTPException(409, "Set up a verified candidate profile first")
        settings = Documents.model_validate(configuration(db, owner, "documents"))
        if job_id:
            current_inputs(db, actor, owner, job_id, options)
        ids = [job_id] if job_id else list(dict.fromkeys(data.job_ids))
        if not ids:
            qualified = qualified_jobs(actor, db, limit=100, offset=0)
            missing = []
            existing = []
            for item in qualified:
                vacancy_id = item["job_id"]
                old = current_package(db, owner, vacancy_id)
                if old and package_view(db, actor, owner, old, check_files=False)["status"] in {
                    "ready",
                    "awaiting_approval",
                }:
                    existing.append(vacancy_id)
                else:
                    missing.append(vacancy_id)
                if len(missing) == settings.max_batch:
                    break
            ids = (missing + existing)[: settings.max_batch]
        if not ids:
            raise HTTPException(409, "Select currently qualified vacancies")
        if len(ids) > settings.max_batch:
            raise HTTPException(422, "Selection exceeds the configured preparation batch size")
        for identifier in ids:
            record(db, owner, identifier)
        identifier = enqueue(
            db, actor, owner, ids, options, settings.max_ai_calls, request.state.correlation
        )
    return schedule(identifier)


@router.post("/jobs/{job_id}/documents/prepare", status_code=202)
def prepare_job(job_id: UUID, data: DocumentPreparation, request: Request, actor: Actor):
    return queue_preparation(data, request, actor, job_id)


@router.post("/documents/batch-prepare", status_code=202)
def prepare_batch(data: DocumentPreparation, request: Request, actor: Actor):
    return queue_preparation(data, request, actor)


def run_query(owner):
    return (
        sa.select(document_runs, runs.c.status.label("execution_status"), runs.c.error_summary)
        .join(
            runs,
            runs.c.id == document_runs.c.execution_id,
        )
        .where(scope(document_runs, owner))
    )


def render_run(row):
    report = row.report
    if row.execution_status == "failed" and report["status"] in {"queued", "running"}:
        report = {**report, "status": "failed"}
    return {
        "id": row.execution_id,
        "created_at": row.created_at,
        "job_ids": row.configuration["jobs"],
        "report": report,
        "error_summary": row.error_summary,
    }


@router.get("/documents/runs")
def list_runs(actor: Actor, db: DB, limit: int = Query(20, ge=1, le=100)):
    rows = db.execute(
        run_query(candidate(db, actor))
        .order_by(
            document_runs.c.created_at.desc(),
            document_runs.c.id.desc(),
        )
        .limit(limit)
    ).mappings()
    return [render_run(row) for row in rows]


@router.get("/documents/runs/{identifier}")
def get_run(identifier: UUID, actor: Actor, db: DB):
    row = (
        db.execute(
            run_query(candidate(db, actor)).where(
                document_runs.c.execution_id == identifier,
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Document run not found")
    return render_run(row)


@router.post("/documents/runs/{identifier}/cancel")
def cancel_run(identifier: UUID, request: Request, actor: Actor, db: DB):
    row = (
        db.execute(
            run_query(candidate(db, actor))
            .where(
                document_runs.c.execution_id == identifier,
            )
            .with_for_update(of=runs)
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Document run not found")
    if row.execution_status not in {"queued", "running"}:
        raise HTTPException(409, "Document run has already finished")
    state = "cancelled" if row.execution_status == "queued" else "cancelling"
    db.execute(
        document_runs.update()
        .where(document_runs.c.id == row.id)
        .values(
            cancelled_at=now(),
            report={**row.report, "status": state},
        )
    )
    if state == "cancelled":
        db.execute(
            runs.update()
            .where(runs.c.id == identifier)
            .values(status="succeeded", completed_at=now())
        )
    audit(
        db, request.state.correlation, "documents.cancel_requested", "execution", actor, identifier
    )
    return {"status": state}


@router.get("/documents/versions")
def list_versions(
    actor: Actor,
    db: DB,
    job_id: UUID | None = None,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    owner = candidate(db, actor)
    query = sa.select(document_versions).where(scope(document_versions, owner))
    if job_id:
        record(db, owner, job_id)
        query = query.where(document_versions.c.job_id == job_id)
    rows = db.execute(
        query.order_by(
            document_versions.c.created_at.desc(),
            document_versions.c.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).mappings()
    return [{**dict(row), "approval": approval(db, owner, row.id)} for row in rows]


@router.get("/documents/versions/{identifier}")
def version_detail(identifier: UUID, actor: Actor, db: DB, compare: bool = False):
    owner = candidate(db, actor)
    row = owned_row(db, document_versions, owner, identifier, "Document")
    source = owned_row(db, document_contents, owner, row.content_id, "Document content")
    original = None
    if compare:
        original = db.scalar(
            sa.select(cv_versions.c.extracted_text).where(
                scope(cv_versions, owner),
                cv_versions.c.id == UUID(source.provenance["master_id"]),
                cv_versions.c.deleted_at.is_(None),
            )
        )
    rendered = None
    if row.artifacts:
        item = row.artifacts[0]
        file = file_row(db, actor, UUID(item["file_id"]))
        if file_integrity(file, item):
            with storage.open(file.storage_key) as original_file:
                rendered = extract(BytesIO(original_file.read()), file.mime_type)
    return {
        **dict(row),
        "content": source.content,
        "provenance": source.provenance,
        "approval": approval(db, owner, row.id),
        "master_text": original,
        "rendered_text": rendered,
    }


@router.get("/documents/versions/{identifier}/download")
def download(identifier: UUID, format: FileFormat, actor: Actor, db: DB, preview: bool = False):
    if preview and format != "pdf":
        raise HTTPException(422, "Preview supports PDF documents")
    owner = candidate(db, actor)
    row = owned_row(db, document_versions, owner, identifier, "Document")
    item = next((item for item in row.artifacts if item["format"] == format), None)
    if not item:
        raise HTTPException(404, "Prepared format not found")
    file = file_row(db, actor, UUID(item["file_id"]))
    if not file_integrity(file, item):
        raise HTTPException(409, "Prepared file failed its integrity check")
    response = storage.download(file.storage_key, file.original_filename, file.mime_type)
    response.headers["cache-control"] = "private, no-store"
    if preview:
        response.headers["content-disposition"] = response.headers["content-disposition"].replace(
            "attachment;",
            "inline;",
            1,
        )
    return response


@router.post("/documents/versions/{identifier}/edit", status_code=202)
def edit_version(identifier: UUID, data: DocumentEdit, request: Request, actor: Actor):
    rate_limit(f"documents:{actor.user_id}", 30, 3600)
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        doc = owned_row(db, document_versions, owner, identifier, "Document")
        package = current_package(db, owner, doc.job_id)
        if not package or identifier not in {package.cv_id, package.letter_id}:
            raise HTTPException(409, "Select the current document before editing")
        options = package.manifest["options"]
        context = current_inputs(db, actor, owner, doc.job_id, options)
        if package_key(context) != package.fingerprint:
            raise HTTPException(409, "Prepare a package from current inputs before editing")
        if doc.kind == "cv" and context["settings"].cv_level == "disabled":
            raise HTTPException(409, "Enable personalization before editing the original CV")
        try:
            checked_selection(
                data.model_dump(include={"claims"}), eligible_catalog(context, doc.kind)
            )
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        edits = {doc.kind: data.model_dump(mode="json")}
        run = enqueue(
            db,
            actor,
            owner,
            [doc.job_id],
            {**options, "regenerate": doc.kind, "edits": edits},
            context["settings"].max_ai_calls,
            request.state.correlation,
        )
        db.execute(packages.update().where(packages.c.id == package.id).values(superseded_at=now()))
    return schedule(run)


@router.get("/application-packages")
def list_packages(
    actor: Actor,
    db: DB,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    job_id: UUID | None = None,
):
    owner = candidate(db, actor)
    query = sa.select(packages).where(scope(packages, owner))
    if job_id:
        record(db, owner, job_id)
        query = query.where(packages.c.job_id == job_id)
    rows = db.execute(
        query.order_by(packages.c.created_at.desc(), packages.c.id.desc())
        .limit(limit)
        .offset(offset)
    ).mappings()
    return [package_view(db, actor, owner, row) for row in rows]


@router.get("/application-packages/{identifier}")
def package_detail(identifier: UUID, actor: Actor, db: DB):
    owner = candidate(db, actor)
    return package_view(
        db, actor, owner, owned_row(db, packages, owner, identifier, "Application package")
    )


@router.post("/documents/versions/{identifier}/{decision}")
def review_document(
    identifier: UUID,
    decision: Literal["approve", "reject"],
    data: Approval,
    request: Request,
    actor: Actor,
    db: DB,
):
    owner = candidate(db, actor, lock=True)
    row = owned_row(db, document_versions, owner, identifier, "Document")
    package = current_package(db, owner, row.job_id)
    if not package or identifier not in {package.cv_id, package.letter_id}:
        raise HTTPException(409, "Review the current package version")
    view = package_view(db, actor, owner, package)
    if view["status"] == "stale" or (
        decision == "approve"
        and (row.validation["status"] != "passed" or view["quality_result"] != "passed")
    ):
        raise HTTPException(409, "A fresh package must pass validation before approval")
    db.execute(
        document_approvals.insert().values(
            candidate_id=owner,
            document_id=identifier,
            reviewer_id=actor.user_id,
            decision="approved" if decision == "approve" else "rejected",
            note=data.note,
        )
    )
    audit(db, request.state.correlation, f"documents.{decision}", "document", actor, identifier)
    return package_view(db, actor, owner, package)


@router.get("/application-packages/{identifier}/handoff")
def handoff(identifier: UUID, actor: Actor, db: DB):
    owner = candidate(db, actor)
    row = owned_row(db, packages, owner, identifier, "Application package")
    result = package_view(db, actor, owner, row)
    if result["status"] != "ready":
        raise HTTPException(409, f"Application package is {result['status']}")
    job = record(db, owner, row.job_id)
    qualification = result["current_qualification"]
    documents = {}
    for kind, doc in result["documents"].items():
        artifacts = [
            {
                **item,
                "download": f"/api/v1/documents/versions/{doc['id']}/download?format={item['format']}",
            }
            for item in doc["artifacts"]
        ]
        documents[kind] = {**doc, "artifacts": artifacts}
    destinations = [
        {
            "listing_id": item.id,
            "source": item.source,
            "application_url": item.details.get("application_url"),
            "source_url": item.details.get("source_url"),
        }
        for item in db.execute(
            sa.select(listings).where(
                scope(listings, owner),
                listings.c.job_id == row.job_id,
            )
        ).mappings()
    ]
    return {
        "package_id": identifier,
        "workspace_id": actor.workspace_id,
        "candidate_id": owner,
        "job_id": row.job_id,
        "jd_id": row.jd_id,
        "assessment_id": qualification["id"],
        "language": qualification["result"]["language"]["status"],
        "additional_eligibility": qualification["result"]["additional"]["status"],
        "vacancy": job.details,
        "destinations": destinations,
        "quality": result["quality_result"],
        "documents": documents,
        **(
            {"supporting": result["supporting"]}
            if result.get("supporting", {}).get("documents")
            else {}
        ),
    }


@router.get("/documents/statistics")
def statistics(actor: Actor, db: DB):
    owner = candidate(db, actor)
    samples = (
        db.execute(
            sa.select(
                sa.func.count().label("provider_attempts"),
                sa.func.sum(ai_usage.c.usage["total_tokens"].as_integer()).label("reported_tokens"),
                sa.func.sum(ai_usage.c.estimated_cost).label("estimated_cost_usd"),
                sa.func.count()
                .filter(ai_usage.c.estimated_cost.is_(None))
                .label("attempts_without_cost"),
            )
            .join(document_runs, document_runs.c.execution_id == ai_usage.c.execution_id)
            .where(scope(document_runs, owner), scope(ai_usage, owner))
        )
        .mappings()
        .one()
    )
    counts = dict(
        db.execute(
            sa.select(document_versions.c.kind, sa.func.count())
            .where(
                scope(document_versions, owner),
            )
            .group_by(document_versions.c.kind)
        ).all()
    )
    return {**samples, "versions": counts}
