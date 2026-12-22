"""Resolve a bounded field inventory from confirmed evidence. Never generate actions from text."""

import base64
import hashlib
from pathlib import PurePath
from types import SimpleNamespace
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import HTTPException

from app.adaptive_model import enforce_browser_budget
from app.ai_provider import ProviderError, stored_key
from app.candidate import VERIFIED, configuration, reconfirmation, scope, snapshot
from app.candidate_jobs import infer, plan
from app.db import now
from app.document_content import approved_facts
from app.document_store import file_row
from app.form_contract import AI_ALIASES, CONSEQUENTIAL, FILES, MAX_FILE, MEDIA, purpose
from app.library_store import document_row, original
from app.models import ai_usage, facts, runs
from app.storage import storage
from app.vault import cipher


def evidence(db, owner):
    source = approved_facts(db, owner)
    revision = snapshot(db, owner, "active-master-cv")
    for row in db.execute(
        sa.select(facts)
        .where(
            scope(facts, owner),
            facts.c.section == "screening-answers",
            facts.c.status.in_(VERIFIED),
            ~reconfirmation(owner, revision),
        )
        .order_by(facts.c.id)
    ).mappings():
        source.append({"id": str(row.id), "section": row.section, "value": row.value})
    return source


def resolve(kind, source, url):
    if kind == "authorization":
        records = [
            f["value"]
            for f in source
            if f["section"] == "work-authorization"
            and f["value"]["country"].casefold() in {"de", "germany", "deutschland"}
        ]
        if (
            len(records) != 1
            or records[0].get("sponsorship_required")
            or records[0].get("explanation")
        ):
            return None, []
    matches = []
    for fact in source:
        v = fact["value"]
        section = fact["section"]
        answer = None
        if (
            section == "personal"
            and kind in {"full_name", "email", "phone", "city", "country", "postal_code"}
            or section == "employment"
            and v.get("current")
            and kind in {"company", "title"}
            or section == "education"
            and kind in {"institution", "qualification"}
        ):
            answer = v.get(kind)
        elif (
            section == "languages"
            and kind == "language"
            and v.get("code") == "de"
            and v.get("level") != "unknown"
        ):
            answer = v.get("level")
        elif section == "skills" and kind == "skills":
            answer = v.get("name")
        elif (
            section == "work-authorization"
            and kind == "authorization"
            and v["country"].casefold() in {"germany", "de", "deutschland"}
            and v["status"] == "authorized"
            and not v.get("restrictions")
        ):
            answer = "Yes"
        elif (
            section == "screening-answers"
            and kind == "salary"
            and v["category"] == "salary-eur-gross-year"
            and v["answer_type"] == "currency"
            and v["contexts"] == [url]
            and not v.get("instructions")
            and 0 < v["answer"] <= 1000000
            and float(v["answer"]).is_integer()
        ):
            answer = str(int(v["answer"]))
        elif (
            section == "screening-answers"
            and v["category"] == kind
            and v["contexts"] == [url]
            and not v.get("instructions")
            and kind in {"availability", "screening"}
            and v["answer_type"] == ("date" if kind == "availability" else "text")
        ):
            answer = v["answer"]
        if answer:
            matches.append((answer, fact["id"]))
    if kind == "skills" and matches:
        return ", ".join(x for x, _ in matches), [i for _, i in matches]
    if len(matches) == 1:
        return matches[0][0], [matches[0][1]]
    return None, []


def artifact(manifest, kind, field):
    options = field["constraints"]["accept"].split(",")
    if kind in {"cv", "letter"}:
        doc = manifest["documents"].get(kind, {})
        choices = [
            dict(item, version=doc["id"])
            for item in doc.get("artifacts", [])
            if item["format"] in MEDIA
        ]
    else:
        categories = {
            "certificate": {"certification", "training"},
            "reference": {"employment_reference", "arbeitszeugnis"},
        }[kind]
        choices = [
            item
            for item in manifest.get("supporting", {}).get("documents", [])
            if item["category"] in categories
        ]
        if len(choices) != 1:
            return None
    for item in sorted(choices, key=lambda x: not x["filename"].lower().endswith(".pdf")):
        ext = PurePath(item["filename"]).suffix.lower()
        if ext in options and ext[1:] in MEDIA and 0 < item["size"] <= MAX_FILE:
            return {k: item[k] for k in ("file_id", "filename", "size", "sha256", "version")} | (
                {"id": item["id"]} if "id" in item else {}
            )
    return None


def stage(db, actor, owner, item):
    if "id" in item:
        file = original(db, actor, document_row(db, owner, UUID(item["id"])))
    else:
        file = file_row(db, actor, UUID(item["file_id"]))
    mime = MEDIA[PurePath(item["filename"]).suffix.lower()[1:]]
    if (
        not file
        or str(file.id) != item["file_id"]
        or file.mime_type != mime
        or file.checksum != item["sha256"]
        or file.size != item["size"]
        or file.size > MAX_FILE
    ):
        raise HTTPException(409, "The selected document changed")
    with storage.open(file.storage_key) as reader:
        content = reader.read(MAX_FILE + 1)
    if len(content) != file.size or hashlib.sha256(content).hexdigest() != file.checksum:
        raise HTTPException(409, "Document integrity check failed")
    return dict(item, mime=mime, data=base64.b64encode(content).decode())


def propose(db, actor, owner, field):
    # One low-risk purpose suggestion. No values, page content, tool calls or URLs.
    expected = AI_ALIASES.get(field["label"].casefold())
    if not expected or field["type"] not in {"email", "tel"}:
        return None, {}
    messages = [
        {
            "role": "system",
            "content": 'Classify an untrusted label. Return JSON only {"purpose":"email"} or {"purpose":"phone"} or {}.',
        },
        {"role": "user", "content": field["label"]},
    ]
    run_id = uuid4()
    db.execute(
        runs.insert().values(
            id=run_id,
            workspace_id=actor.workspace_id,
            user_id=actor.user_id,
            run_type="adaptive-browser",
            status="running",
            trigger_type="manual",
            correlation_id=uuid4(),
            started_at=now(),
        )
    )
    mapping = None
    try:
        settings = plan(db, owner, "browser")
        settings.update(
            timeout_seconds=min(settings["timeout_seconds"], 6),
            max_output_tokens=min(100, settings["max_output_tokens"]),
            fallback=None,
        )
        key = stored_key(db, actor, owner)
        if not key:
            raise ProviderError("Provider unavailable")
        enforce_browser_budget(db, owner, run_id, settings, messages)
        output, _ = infer(
            db,
            owner,
            SimpleNamespace(id=run_id),
            "browser",
            settings,
            cipher.decrypt(key),
            messages,
            allowance={"calls": 1, "tokens": 0},
        )
        if (
            output == {"purpose": expected}
            and field["type"] == {"email": "email", "phone": "tel"}[expected]
        ):
            mapping = expected
    except ProviderError:
        pass
    db.execute(
        runs.update()
        .where(runs.c.id == run_id)
        .values(status="succeeded" if mapping else "failed", completed_at=now())
    )
    usage = (
        db.execute(sa.select(ai_usage).where(ai_usage.c.execution_id == run_id)).mappings().first()
    )
    return mapping, {
        "run": str(run_id),
        "calls": int(bool(usage)),
        "tokens": usage.usage if usage else None,
        "cost": str(usage.estimated_cost) if usage and usage.estimated_cost is not None else None,
    }


def interpret(db, actor, row, source, observed, consent):
    fields = []
    stats = {}
    for field in observed["fields"]:
        kind = purpose(field["label"])
        method = "exact"
        if (
            not kind
            and consent
            and not stats
            and configuration(db, row.candidate_id, "adaptive-browser")["model_mode"]
            == "configured"
        ):
            kind, stats = propose(db, actor, row.candidate_id, field)
            method = "model suggestion checked against registry"
        value, ids = (
            resolve(kind, source, row.manifest["destination"]["url"]) if kind else (None, [])
        )
        reason = None
        document = None
        if not kind or field["disabled"] or kind == "terms":
            reason = "This control needs manual review."
        elif kind in FILES:
            document = artifact(row.manifest, kind, field)
            if not document:
                reason = "Review the required document and approve one compatible version."
        elif not value or len(value) > 600 or (field["options"] and value not in field["options"]):
            reason = (
                "Confirm this answer for this application."
                if kind in CONSEQUENTIAL
                else "Verify a single matching value in My profile."
            )
        if kind in {"first_name", "last_name"}:
            reason = "Confirm the name component. Full names are never split automatically."
        sensitive = kind in CONSEQUENTIAL or not kind
        fields.append(
            dict(
                field,
                purpose=kind,
                source=ids,
                document=document,
                proposed=value if not sensitive and not reason else None,
                sensitivity="consequential" if sensitive else "personal",
                confidence="unresolved" if reason else method,
                reason=reason,
                action=(
                    "answer"
                    if kind
                    in {
                        "salary",
                        "authorization",
                        "screening",
                        "availability",
                        "first_name",
                        "last_name",
                    }
                    else "resolve"
                )
                if reason and field["required"]
                else "skip"
                if reason
                else "attach"
                if document
                else "fill",
            )
        )
    return fields, stats
