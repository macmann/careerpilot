"""Document materialization, package assembly and the Phase 06 readiness boundary."""

import hashlib
import re
from datetime import UTC, datetime
from io import BytesIO
from time import monotonic
from types import SimpleNamespace
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException

from app.ai_provider import ProviderError
from app.candidate import fingerprint, scope
from app.candidate_jobs import BudgetError
from app.cv_text import DOCX, PDF
from app.db import engine, now, owned
from app.document_content import (
    current_inputs,
    cv_blocks,
    letter_blocks,
    package_key,
    render_inputs,
    select_content,
)
from app.document_models import document_approvals, document_versions, packages
from app.document_render import TEMPLATES, inspect, render_docx, render_pdf
from app.job_store import event
from app.models import files, profiles
from app.storage import storage

MIME = {"pdf": PDF, "docx": DOCX}


def issue(code, message, severity="critical"):
    return {"code": code, "message": message, "severity": severity}


def owned_row(db, table, owner, identifier, label):
    row = (
        db.execute(sa.select(table).where(scope(table, owner), table.c.id == identifier))
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, f"{label} not found")
    return row


def current_package(db, owner, job_id):
    return (
        db.execute(
            sa.select(packages).where(
                scope(packages, owner),
                packages.c.job_id == job_id,
                packages.c.superseded_at.is_(None),
            )
        )
        .mappings()
        .one_or_none()
    )


def file_row(db, actor, identifier):
    return (
        db.execute(
            sa.select(files).where(
                owned(files, actor, "owner_user_id"),
                files.c.id == identifier,
                files.c.category == "prepared_document",
            )
        )
        .mappings()
        .one_or_none()
    )


def file_integrity(row, artifact):
    if not row or row.checksum != artifact["sha256"] or row.mime_type != MIME[artifact["format"]]:
        return False
    try:
        with storage.open(row.storage_key) as source:
            return hashlib.file_digest(source, "sha256").hexdigest() == artifact["sha256"]
    except (OSError, ValueError):
        return False


def assets_valid(db, actor, doc):
    return bool(doc.artifacts) and all(
        file_integrity(
            file_row(db, actor, UUID(item["file_id"])),
            item,
        )
        for item in doc.artifacts
    )


def approval(db, owner, identifier):
    row = (
        db.execute(
            sa.select(document_approvals)
            .where(
                scope(document_approvals, owner),
                document_approvals.c.document_id == identifier,
            )
            .order_by(document_approvals.c.created_at.desc(), document_approvals.c.id.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    return row.decision if row else "pending"


def filename(ctx, kind, extension):
    title = ctx["job"].details.get("title") or "application"
    employer = ctx["job"].details.get("employer") or "employer"
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", f"{employer}-{title}").strip("-")[:90]
    return f"{slug or 'JobRovo'}-{'CV' if kind == 'cv' else 'Cover-Letter'}.{extension}"


def original_data(ctx):
    master = ctx["master"]
    with storage.open(master.storage_key) as source:
        data = source.read(20 * 1024**2 + 1)
    digest = hashlib.sha256(data).hexdigest()
    if digest != master.checksum or digest != master.stored_checksum:
        raise ValueError("The original master CV checksum does not match")
    return data


def prepare_source(ctx, content, settings, kind):
    original = content["mode"] == "original"
    problems = []
    output = []
    if original:
        source_format = next(
            (name for name, mime in MIME.items() if mime == ctx["master"].mime_type), None
        )
        if not source_format or source_format not in settings["formats"]:
            raise ValueError("Select the original CV format or upload a compatible master CV")
        if not settings["attest_original_cv"]:
            problems.append(
                issue(
                    "original_attestation",
                    "Confirm the original CV is accurate and safe to share",
                    "major",
                )
            )
        payload = original_data(ctx)
        output.append((source_format, payload, inspect(payload, MIME[source_format])))
    else:
        blocks = (
            cv_blocks(ctx, content, settings)
            if kind == "cv"
            else letter_blocks(ctx, content, settings)
        )
        if kind == "cv" and len(blocks) < 3:
            raise ValueError("A CV requires approved identity and professional content")
        if kind == "letter" and not content.get("claims"):
            raise ValueError("A cover letter requires a verified professional claim")
        template = TEMPLATES[settings["template"]]
        hint = re.fullmatch(
            r"\s*([1-9]|1[0-5])(?:\s*pages?)?\s*", settings["length"] or "", re.IGNORECASE
        )
        max_pages = int(hint[1]) if hint else (5 if kind == "cv" else 2)
        for format_name in settings["formats"]:
            renderer = render_pdf if format_name == "pdf" else render_docx
            data = renderer(blocks, template, settings["language"])
            output.append((format_name, data, inspect(data, MIME[format_name], blocks, max_pages)))
        for item in content.get("semantic", []):
            problems.append(issue("semantic_review", item["explanation"], item["severity"]))
    return output, problems


def create_version(actor, owner, ctx, kind, content, key, settings):
    written = []
    started = monotonic()
    try:
        # Validate all output before persisting any artifact references.
        output, issues = prepare_source(ctx, content.content, settings, kind)
    except Exception as error:  # noqa: BLE001
        message = (
            str(error)
            if isinstance(error, ValueError)
            else "Document rendering or file validation failed"
        )
        output, issues = [], [issue("document_invalid", message[:220])]
    try:
        with engine.begin() as db:
            artifacts = []
            for format_name, data, validation in output:
                name = filename(ctx, kind, format_name)
                meta = storage.save(
                    SimpleNamespace(
                        filename=name,
                        content_type=MIME[format_name],
                        file=BytesIO(data),
                    ),
                    master_cv=True,
                )
                written.append(meta["storage_key"])
                meta["category"] = "prepared_document"
                file_id = db.scalar(
                    files.insert()
                    .values(
                        workspace_id=actor.workspace_id,
                        owner_user_id=actor.user_id,
                        **meta,
                    )
                    .returning(files.c.id)
                )
                artifacts.append(
                    {
                        "file_id": str(file_id),
                        "filename": name,
                        "format": format_name,
                        "sha256": meta["checksum"],
                        "size": meta["size"],
                        "validation": validation,
                    }
                )
            severity = {item["severity"] for item in issues}
            status = (
                "failed"
                if "critical" in severity
                else "requires_review"
                if "major" in severity
                else "passed"
            )
            return (
                db.execute(
                    document_versions.insert()
                    .values(
                        candidate_id=owner,
                        job_id=ctx["job"].id,
                        content_id=content.id,
                        kind=kind,
                        fingerprint=key,
                        render_settings=settings,
                        artifacts=artifacts,
                        validation={
                            "candidate_text_review": bool(content.content.get("motivation")),
                            "status": status,
                            "issues": issues,
                            "duration_ms": round((monotonic() - started) * 1000),
                        },
                    )
                    .returning(document_versions)
                )
                .mappings()
                .one()
            )
    except Exception:
        for storage_key in written:
            storage.remove(storage_key)
        raise


def prepare_kind(run, actor, owner, ctx, kind, allowance, options):
    force = options.get("regenerate") == kind
    edit = options.get("edits", {}).get(kind)
    failure = None
    with engine.begin() as db:
        try:
            content, reused_content = select_content(
                db,
                run,
                actor,
                owner,
                ctx,
                kind,
                allowance,
                force,
                edit,
            )
        except (ValueError, ProviderError) as error:
            failure = error
    if failure:
        raise failure
    settings = render_inputs(ctx, kind)
    key = fingerprint({"content": str(content.id), "settings": settings, "renderer": 1})
    if not force and not edit:
        with engine.connect() as db:
            version = (
                db.execute(
                    sa.select(document_versions)
                    .where(
                        scope(document_versions, owner),
                        document_versions.c.fingerprint == key,
                        document_versions.c.validation["status"].as_string() == "passed",
                    )
                    .order_by(document_versions.c.created_at.desc(), document_versions.c.id.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if (
                version
                and assets_valid(db, actor, version)
                and approval(db, owner, version.id) != "rejected"
            ):
                return version, reused_content, True
    return create_version(actor, owner, ctx, kind, content, key, settings), reused_content, False


def package_view(db, actor, owner, row, check_files=True, *, include_support=True):
    blockers = list(row.quality["issues"])
    documents = {}
    for kind, identifier in (("cv", row.cv_id), ("letter", row.letter_id)):
        if identifier is None:
            continue
        doc = owned_row(db, document_versions, owner, identifier, "Document")
        decision = approval(db, owner, identifier)
        documents[kind] = {
            "id": doc.id,
            "artifacts": doc.artifacts,
            "validation": doc.validation,
            "approval": decision,
        }
        if (
            check_files
            and doc.validation["status"] == "passed"
            and not assets_valid(db, actor, doc)
        ):
            blockers.append(
                issue("artifact_integrity", "A prepared file is missing or its checksum changed")
            )
        if decision == "rejected":
            blockers.append(issue("rejected", "A candidate rejected an exact prepared version"))
    issues = [*blockers]
    stale = bool(row.superseded_at)
    qualification = None
    if not stale:
        try:
            ctx = current_inputs(db, actor, owner, row.job_id, row.manifest["options"])
            stale = package_key(ctx) != row.fingerprint
            if not stale:
                qualification = ctx["decision"]
        except HTTPException as error:
            stale = True
            issues.append(issue("stale_qualification", str(error.detail)))
    waiting = any(
        (row.manifest["review"].get(kind) or doc["validation"].get("candidate_text_review"))
        and doc["approval"] != "approved"
        for kind, doc in documents.items()
    )
    if stale:
        state = "stale"
    elif blockers:
        state = (
            "blocked"
            if any(item["severity"] == "critical" for item in blockers)
            else "requires_review"
        )
    elif waiting:
        state = "awaiting_approval"
    else:
        state = "ready"
    quality = "passed" if not blockers else "failed" if state == "blocked" else "requires_review"
    result = {
        **dict(row),
        "documents": documents,
        "status": state,
        "quality_result": quality if not stale else "stale",
        "issues": issues,
        "approval_status": "pending" if waiting else "complete",
        "current_qualification": qualification,
    }

    if include_support:
        from app.package_support import state as support_state

        support = support_state(db, actor, owner, row, result)
        if support["revision"] or support["requirements"]:
            result["supporting"] = support
            if result["status"] == "ready" and (
                support["missing"]
                or support["issues"]
                or (support["documents"] and not support["approved"])
            ):
                result["status"] = "awaiting_approval"
                result["approval_status"] = "pending"
    return result


def prepare_vacancy(run, actor, owner, job_id, options, allowance, active):
    with engine.connect() as db:
        ctx = current_inputs(db, actor, owner, job_id, options)
        previous = current_package(db, owner, job_id)
        key = package_key(ctx)
        if (
            previous
            and previous.fingerprint == key
            and not options.get("regenerate")
            and not options.get("edits")
        ):
            existing = package_view(db, actor, owner, previous)
            if existing["status"] in {"ready", "awaiting_approval"}:
                return {
                    "package_id": str(previous.id),
                    "state": existing["status"],
                    "package_reused": True,
                    "content_reuse": 0,
                    "render_reuse": 0,
                }
        since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        created_today = db.scalar(
            sa.select(sa.func.count())
            .select_from(packages)
            .where(
                scope(packages, owner),
                packages.c.created_at >= since,
            )
        )
        if created_today >= ctx["settings"].max_packages_per_day:
            return {
                "state": "budget_blocked",
                "error": "The daily document package limit has been reached",
            }
    prepared = {}
    issues = []
    cache = {"content_reuse": 0, "render_reuse": 0}
    if ctx["letter"]["issue"]:
        issues.append(issue("letter_policy", ctx["letter"]["issue"], "major"))
    for kind in ["cv", "letter"] if ctx["letter"]["generate"] else ["cv"]:
        if not active():
            return {"state": "cancelled", **cache}
        try:
            doc, reused_content, reused_render = prepare_kind(
                run, actor, owner, ctx, kind, allowance, options
            )
            prepared[kind] = doc
            cache["content_reuse"] += int(reused_content)
            cache["render_reuse"] += int(reused_render)
            issues.extend(
                {**item, "document": kind}
                for item in doc.validation["issues"]
                if item["severity"] != "minor"
            )
        except BudgetError as error:
            issues.append(issue("budget_blocked", str(error), "major"))
        except (ProviderError, ValueError) as error:
            issues.append(
                issue(
                    "unsupported_claims"
                    if isinstance(error, ProviderError) and "unsupported evidence" in str(error)
                    else "preparation_failed",
                    str(error),
                )
            )
    if not active():
        return {"state": "cancelled", **cache}
    stored_options = {key: options.get(key) for key in ("letter_requirement", "include_letter")}
    with engine.begin() as db:
        db.execute(sa.select(profiles.c.id).where(profiles.c.id == owner).with_for_update())
        fresh = current_inputs(db, actor, owner, job_id, stored_options)
        if package_key(fresh) != key:
            raise HTTPException(409, "Document inputs changed while processing")
        db.execute(
            packages.update()
            .where(
                scope(packages, owner),
                packages.c.job_id == job_id,
                packages.c.superseded_at.is_(None),
            )
            .values(superseded_at=now())
        )
        decision = fresh["decision"]
        row = (
            db.execute(
                packages.insert()
                .values(
                    candidate_id=owner,
                    job_id=job_id,
                    jd_id=ctx["jd"].id,
                    execution_id=run.id,
                    cv_id=prepared["cv"].id if "cv" in prepared else None,
                    letter_id=prepared["letter"].id if "letter" in prepared else None,
                    fingerprint=key,
                    manifest={
                        "master_cv_id": str(ctx["master"].id),
                        "assessment_id": str(decision["id"]),
                        "options": stored_options,
                        "letter_policy": ctx["letter"],
                        "review": {
                            "cv": ctx["settings"].require_cv_review,
                            "letter": ctx["settings"].require_letter_review,
                        },
                        "title": ctx["job"].details.get("title"),
                        "employer": ctx["job"].details.get("employer"),
                    },
                    quality={"issues": issues},
                )
                .returning(packages)
            )
            .mappings()
            .one()
        )
        result = package_view(db, actor, owner, row)
        event(
            db,
            owner,
            job_id,
            "document_package_prepared",
            {"package_id": str(row.id), "status": result["status"]},
            run.id,
        )
    return {"package_id": str(row.id), "state": result["status"], "package_reused": False, **cache}
