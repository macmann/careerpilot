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
        r"degree certificate|university diploma|academic qualifications?|hochschulzeugnis|abschlusszeugnis|studienabschluss",
    ),
    ("transcript", {"transcript"}, r"academic transcript|transcript of records|notenspiegel"),
    (
        "language",
        {"language"},
        r"language certificates?|language proficiency (?:certificates?|evidence)|sprachzertifikat(?:e)?|sprachnachweis(?:e)?",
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
        r"(?<!degree )(?<!language )(?<!proficiency )certificat(?:e|ion)s?|zertifizierung(?:en)?|zertifikat(?:e|en)?",
    ),
)
CREDENTIALS = {
    key: re.compile(rf"(?<!\w)(?:{aliases})(?!\w)", re.IGNORECASE)
    for key, aliases in {
        "scrum": r"scrum|psm|csm|pspo|cspo",
        "itil": "itil",
        "prince2": r"prince[ -]?2",
        "pmp": r"pmp|project management professional",
        "aws": r"aws|amazon web services",
        "azure": "azure",
        "kubernetes": r"kubernetes|cka|ckad|cks",
    }.items()
}
DOCUMENT_REQUEST = re.compile(
    r"\b(?:attach|upload|submit|enclose|send|einreichen|einzureichen|eingereicht|beifügen|beizufügen|beigefügt|hochladen|hochzuladen|hochgeladen|mitsenden|beilegen)\b"
    r"|\b(?:(?:please|must|shall|required to|should) (?:provide|include)|(?:provide|include) (?:an? |the |your )?(?:optional |a copy of |proof of |evidence of ))"
    r"|\b(?:fügen\b.{0,150}\bbei|reichen\b.{0,150}\bein|laden\b.{0,150}\bhoch)\b"
    r"|\b(?:proof of|evidence of|copy of|copies of|nachweis(?:e)? (?:über|der|des)|kopie(?:n)? (?:von|der|des))\b"
    r"|\b(?:must|should) be (?:attached|submitted|uploaded|provided)\b"
    r"|\b(?:required|mandatory|optional) (?:attachments?|supporting documents?)\b"
    r"|\b(?:erforderliche|optionale|verpflichtende) (?:unterlagen|anlagen)\b",
    re.IGNORECASE,
)
NON_REQUEST = re.compile(
    r"\b(?:not required|not necessary|need not|do not (?:send|submit|attach|upload|provide)|"
    r"may omit|nicht erforderlich|nicht notwendig|nicht (?:ein(?:zu)?reichen|bei(?:zu)?fügen|hoch(?:zu)?laden))\b",
    re.IGNORECASE,
)
MANDATORY = re.compile(
    r"\b(?:required|mandatory|must|erforderlich(?:e|en)?|verpflichtend(?:e|en)?|zwingend|"
    r"muss|müssen|sind (?:einzureichen|beizufügen|hochzuladen))\b",
    re.IGNORECASE,
)
OPTIONAL = re.compile(
    r"\b(?:optional(?:e|en|er|es)?|if available|preferred|falls vorhanden|freiwillig|erwünscht)\b",
    re.IGNORECASE,
)


def credential_names(text):
    return [name for name, pattern in CREDENTIALS.items() if pattern.search(text)]


def credential_options(text):
    names = credential_names(text)
    if len(names) == 2:
        first, second = sorted(
            (CREDENTIALS[name].search(text) for name in names), key=lambda match: match.start()
        )
        between = text[first.end() : second.start()]
        if re.fullmatch(
            r"(?:[ -]+(?:certifications?|certificates?|zertifizierung|zertifikat))?"
            r"\s+(?:or|oder)\s+(?:(?:a|an|the|your|ein|eine|das)\s+)?",
            between,
            flags=re.IGNORECASE,
        ):
            return ["|".join(names)]
    return names


def attachment_clauses(source):
    for sentence in re.split(
        r"(?<=[.!?])\s+|[;\n]+|\b(?:and|und)\s+(?=(?:you\s+|sie\s+)?"
        r"(?:must|müssen|muss|hold|possess|have|attach|submit|upload|provide|include|"
        r"einreichen|beifügen|hochladen|besitzen|vorweisen)\b)",
        source[:60000],
        flags=re.IGNORECASE,
    ):
        clean = " ".join(sentence.split())
        if not DOCUMENT_REQUEST.search(clean) or NON_REQUEST.search(clean):
            continue
        yield from re.split(
            r"\s+(?:and|und)\s+(?=(?:(?:a|an|the|ein|eine|ein(?:en|em))\s+)?"
            r"(?:optional(?:e|en|er|es)?|required|mandatory|erforderlich(?:e|en)?|"
            r"verpflichtend(?:e|en)?)\b)",
            clean,
            flags=re.IGNORECASE,
        )


def requested_documents(source):
    found = {}
    for clean in attachment_clauses(source):
        required = bool(MANDATORY.search(clean) and not OPTIONAL.search(clean))
        for key, categories, pattern in REQUIREMENTS:
            if not re.search(rf"\b(?:{pattern})\b", clean, re.IGNORECASE):
                continue
            credentials = credential_options(clean) if key == "certification" else []
            for credential in credentials or [None]:
                rule_key = (key, credential)
                if rule_key not in found or required and not found[rule_key]["required"]:
                    found[rule_key] = {
                        "id": key,
                        "categories": sorted(categories),
                        "requirement": clean[:360],
                        "required": required,
                        **({"credential": credential} if credential else {}),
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
    title = " ".join(
        (entry["title"], entry.get("filename", "").replace("_", " "), entry.get("language") or "")
    ).casefold()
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
    if credential := requirement.get("credential"):
        return bool(set(credential.split("|")).intersection(credential_names(title)))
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
