"""Exact-version supporting attachments for candidate-controlled manual handoff."""

import hashlib
import re
from pathlib import Path
from tempfile import SpooledTemporaryFile
from uuid import UUID
from zipfile import ZIP_STORED, ZipFile

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import Field

from app.candidate import candidate, fingerprint, scope
from app.candidate_schemas import Strict
from app.db import audit, now, owned
from app.document_models import packages
from app.job_models import descriptions, listings
from app.library_models import fact_evidence, library_documents, package_support
from app.library_store import document_row, original
from app.models import files
from app.security import DB, Actor
from app.storage import storage

router = APIRouter(prefix="/application-packages")
MAX_PACKAGE = 80 * 1024**2
REQUIREMENTS = (
    (
        "education",
        {"degree"},
        r"degree certificate|university diploma|hochschulzeugnis|abschlusszeugnis",
    ),
    ("transcript", {"transcript"}, r"academic transcript|transcript of records|notenspiegel"),
    (
        "language",
        {"language"},
        r"language certificate|language proficiency (?:certificate|evidence)|sprachzertifikat|sprachnachweis",
    ),
    (
        "employment",
        {"employment_reference", "arbeitszeugnis"},
        r"employment references?|reference letters?|arbeitszeugnis(?:se)?",
    ),
    ("portfolio", {"portfolio"}, r"project portfolio|work samples?|arbeitsproben"),
    (
        "certification",
        {"certification", "training"},
        r"(?:professional |training |scrum |pmp |aws |azure |kubernetes )certificate|zertifikat",
    ),
)
REQUEST = re.compile(
    r"\b(?:submit|provide|attach|upload|include|send|einreichen|beifügen|hochladen|required|mandatory|must|erforderlich|verpflichtend)\b",
    re.IGNORECASE,
)
MANDATORY = re.compile(
    r"\b(?:required|mandatory|must|erforderlich|verpflichtend|zwingend)\b", re.IGNORECASE
)
OPTIONAL = re.compile(
    r"\b(?:optional|if available|preferred|falls vorhanden|freiwillig|erwünscht)\b", re.IGNORECASE
)


def requested_documents(source):
    found = {}
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", source[:60000]):
        clean = " ".join(sentence.split())
        if not REQUEST.search(clean) or re.search(
            r"\b(?:not required|not necessary|do not (?:send|submit|attach)|nicht erforderlich)\b",
            clean,
            re.IGNORECASE,
        ):
            continue
        for key, categories, pattern in REQUIREMENTS:
            if re.search(pattern, clean, re.IGNORECASE):
                required = bool(MANDATORY.search(clean) and not OPTIONAL.search(clean))
                if key not in found or required and not found[key]["required"]:
                    found[key] = {
                        "id": key,
                        "categories": sorted(categories),
                        "requirement": clean[:360],
                        "required": required,
                    }
    return list(found.values())


def package_requirements(db, owner, row):
    source = db.scalar(
        sa.select(descriptions.c.original).where(
            scope(descriptions, owner),
            descriptions.c.id == row.jd_id,
            descriptions.c.job_id == row.job_id,
        )
    )
    return requested_documents(source or "")


def snapshot(db, owner, package_id):
    return (
        db.execute(
            sa.select(package_support)
            .where(
                scope(package_support, owner),
                package_support.c.package_id == package_id,
            )
            .order_by(package_support.c.revision.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


def expired(row):
    expiry = row.details.get("expiration_date")
    return bool(expiry and now().date().isoformat()[: len(expiry)] > expiry)


def item_data(row, file):
    return {
        "id": str(row.id),
        "file_id": str(file.id),
        "title": row.title,
        "category": row.category,
        "version": row.version,
        "filename": file.original_filename,
        "mime_type": file.mime_type,
        "sha256": file.checksum,
        "size": file.size,
    }


def relevant(entry, requirement):
    if entry["category"] not in requirement["categories"]:
        return False
    terms = requirement["requirement"].casefold()
    title = (" ".join((entry["title"], entry.get("language") or ""))).casefold()
    if requirement["id"] == "language":
        language_tags = {
            "german": {"german", "deutsch", "de"},
            "english": {"english", "englisch", "en"},
            "french": {"french", "französisch", "fr"},
            "spanish": {"spanish", "spanisch", "es"},
        }
        for synonyms in language_tags.values():
            if any(re.search(rf"\b{re.escape(word)}\b", terms) for word in synonyms):
                return any(re.search(rf"\b{re.escape(word)}\b", title) for word in synonyms)
    if requirement["id"] == "certification":
        named = [word for word in ("scrum", "pmp", "aws", "azure", "kubernetes") if word in terms]
        return not named or any(word in title for word in named)
    return True


def choices(db, actor, owner, row):
    from app.application_rules import destinations_for
    from app.job_store import record

    job = record(db, owner, row.job_id)
    destinations = [
        item.details
        for item in db.execute(
            sa.select(listings.c.details).where(
                scope(listings, owner),
                listings.c.job_id == row.job_id,
            )
        )
    ]
    return destinations_for({"vacancy": job.details, "destinations": destinations}, False)


def manifest_key(row, base, entries, destination):
    generated = {
        kind: {
            "id": str(document["id"]),
            "artifacts": [
                {"id": str(asset["file_id"]), "sha256": asset["sha256"], "format": asset["format"]}
                for asset in document["artifacts"]
            ],
        }
        for kind, document in base["documents"].items()
    }
    return fingerprint(
        {
            "package": str(row.id),
            "fingerprint": row.fingerprint,
            "destination": destination,
            "generated": generated,
            "supporting": entries,
        }
    )


def state(db, actor, owner, row, base, *, include_library=False):
    revision = snapshot(db, owner, row.id)
    entries = revision.entries if revision else []
    requirements = package_requirements(db, owner, row)
    valid = []
    issues = []
    for entry in entries:
        try:
            doc = document_row(db, owner, UUID(entry["id"]))
            file = original(db, actor, doc)
            if doc.archived_at or expired(doc) or item_data(doc, file) != entry:
                raise HTTPException(409, "Attachment changed")
            valid.append({**entry, "language": doc.details.get("language")})
        except HTTPException:
            issues.append(
                f"{entry['title']} changed, expired, or was archived. Review the attachments again."
            )
    if revision and revision.destination not in {
        item["url"] for item in choices(db, actor, owner, row)
    }:
        issues.append("The approved destination is no longer available")
    if len(valid) != len(entries):
        valid = []
    missing = [
        requirement
        for requirement in requirements
        if requirement["required"] and not any(relevant(entry, requirement) for entry in valid)
    ]
    total = sum(entry["size"] for entry in entries) + sum(
        asset["size"] for doc in base["documents"].values() for asset in doc["artifacts"]
    )
    if total > MAX_PACKAGE:
        issues.append("The combined file size exceeds the manual package download limit")
    key = manifest_key(row, base, entries, revision.destination) if revision else None
    approved = bool(
        revision
        and revision.approved_at
        and revision.manifest_key == key
        and not issues
        and not missing
    )
    result = {
        "revision": revision.revision if revision else None,
        "manifest_key": key,
        "destination": revision.destination if revision else None,
        "documents": entries,
        "requirements": requirements,
        "missing": missing,
        "issues": issues,
        "approved": approved,
        "total_size": total,
    }
    if include_library:
        selected = {entry["id"] for entry in entries}
        verified = sa.exists(
            sa.select(fact_evidence.c.id).where(
                fact_evidence.c.document_id == library_documents.c.id,
                fact_evidence.c.candidate_id == owner,
                fact_evidence.c.status == "verified",
            )
        )
        available = []
        rows = db.execute(
            sa.select(library_documents, verified.label("verified"))
            .join(files, files.c.id == library_documents.c.file_id)
            .where(
                scope(library_documents, owner),
                owned(files, actor, "owner_user_id"),
                library_documents.c.archived_at.is_(None),
            )
            .order_by(library_documents.c.created_at.desc())
            .limit(100)
        ).mappings()
        for item in rows:
            if expired(item):
                continue
            entry = item_data(item, original(db, actor, item))
            entry["language"] = item.details.get("language")
            available.append(
                {
                    **entry,
                    "verified": item.verified,
                    "selected": entry["id"] in selected,
                    "recommendations": [rule for rule in requirements if relevant(entry, rule)],
                }
            )
        result["available"] = available
        result["destinations"] = choices(db, actor, owner, row)
    return result


class Selection(Strict):
    document_ids: list[UUID] = Field(default_factory=list, max_length=12)
    destination: str = Field(max_length=2048)


class Approval(Strict):
    manifest_key: str = Field(pattern=r"^[a-f0-9]{64}$")


def owned_package(db, actor, identifier, *, lock=False):
    from app.document_store import owned_row, package_view

    owner = candidate(db, actor, lock=lock)
    row = owned_row(db, packages, owner, identifier, "Application package")
    return owner, row, package_view(db, actor, owner, row, include_support=False)


@router.get("/{identifier}/supporting")
def details(identifier: UUID, actor: Actor, db: DB):
    owner, row, base = owned_package(db, actor, identifier)
    return {
        **state(db, actor, owner, row, base, include_library=True),
        "base_status": base["status"],
    }


@router.put("/{identifier}/supporting")
def select(identifier: UUID, data: Selection, request: Request, actor: Actor, db: DB):
    owner, row, base = owned_package(db, actor, identifier, lock=True)
    if base["status"] in {"stale", "blocked"}:
        raise HTTPException(409, "Prepare a current application package first")
    if data.destination not in {item["url"] for item in choices(db, actor, owner, row)}:
        raise HTTPException(422, "Choose an available manual application destination")
    entries = []
    for document_id in sorted(set(data.document_ids)):
        document = document_row(db, owner, document_id)
        if document.archived_at or expired(document):
            raise HTTPException(409, "Archived or expired documents cannot be attached")
        entries.append(item_data(document, original(db, actor, document)))
    previous = snapshot(db, owner, row.id)
    key = manifest_key(row, base, entries, data.destination)
    if not previous or key != previous.manifest_key:
        db.execute(
            package_support.insert().values(
                package_id=row.id,
                candidate_id=owner,
                revision=previous.revision + 1 if previous else 1,
                entries=entries,
                destination=data.destination,
                manifest_key=key,
            )
        )
        audit(
            db,
            request.state.correlation,
            "package.support_updated",
            "application_package",
            actor,
            row.id,
        )
    return state(db, actor, owner, row, base, include_library=True)


@router.post("/{identifier}/supporting/approve")
def approve(identifier: UUID, data: Approval, request: Request, actor: Actor, db: DB):
    owner, row, base = owned_package(db, actor, identifier, lock=True)
    result = state(db, actor, owner, row, base)
    if base["status"] != "ready" or result["missing"] or result["issues"]:
        raise HTTPException(
            409, "Resolve document reviews and missing or changed attachments first"
        )
    current = snapshot(db, owner, row.id)
    if (
        not current
        or current.manifest_key != data.manifest_key
        or result["manifest_key"] != data.manifest_key
    ):
        raise HTTPException(
            409, "The package changed. Review the exact files and destination again"
        )
    if not current.approved_at:
        db.execute(
            package_support.update()
            .where(package_support.c.id == current.id)
            .values(approved_at=now())
        )
        audit(
            db,
            request.state.correlation,
            "package.support_approved",
            "application_package",
            actor,
            row.id,
            {"revision": current.revision},
        )
    return state(db, actor, owner, row, base)


def write_entry(bundle, position, item, file):
    name = Path(item["filename"].replace("\\", "/")).name or "document"
    name = re.sub(r"[\x00-\x1f\x7f]", "_", name)
    digest = hashlib.sha256()
    size = 0
    with (
        storage.open(file.storage_key) as original_bytes,
        bundle.open(f"{position:02d}-{name}", "w") as target,
    ):
        while chunk := original_bytes.read(65536):
            size += len(chunk)
            if size > item["size"]:
                raise HTTPException(409, "An approved file changed")
            digest.update(chunk)
            target.write(chunk)
    if size != item["size"] or digest.hexdigest() != item["sha256"]:
        raise HTTPException(409, "An approved file changed")


@router.get("/{identifier}/supporting/archive")
def download(identifier: UUID, actor: Actor, db: DB):
    from app.document_store import file_row

    owner, row, base = owned_package(db, actor, identifier)
    result = state(db, actor, owner, row, base)
    if base["status"] != "ready" or not result["approved"]:
        raise HTTPException(409, "Approve the current exact-version package before downloading")
    bundle_file = SpooledTemporaryFile(max_size=1024**2)  # noqa: SIM115 - streamed after returning
    try:
        position = 1
        with ZipFile(bundle_file, "w", compression=ZIP_STORED) as bundle:
            for document in base["documents"].values():
                for asset in document["artifacts"]:
                    file = file_row(db, actor, UUID(asset["file_id"]))
                    if not file:
                        raise HTTPException(409, "An approved file is unavailable")
                    write_entry(bundle, position, asset, file)
                    position += 1
            for item in result["documents"]:
                document = document_row(db, owner, UUID(item["id"]))
                write_entry(bundle, position, item, original(db, actor, document))
                position += 1
        bundle_file.seek(0)
    except OSError:
        bundle_file.close()
        raise HTTPException(409, "An approved file is unavailable") from None
    except Exception:
        bundle_file.close()
        raise

    def chunks():
        with bundle_file:
            while chunk := bundle_file.read(65536):
                yield chunk

    return StreamingResponse(
        chunks(),
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="jobrovo-application-package.zip"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
