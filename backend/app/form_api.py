"""Append-only application preparation checkpoints. No submission credentials or receipts."""

import os
import re
from dataclasses import asdict
from datetime import date
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from app import private_browser as browser
from app.application_api import owned_application, verify_current
from app.application_models import application_events
from app.assessment_models import decisions
from app.candidate import configuration, fingerprint, snapshot
from app.candidate_schemas import Strict
from app.db import audit
from app.form_contract import REGISTRY, capabilities
from app.form_resolution import evidence, interpret, resolve, stage
from app.private_grants import DESTINATION, OFFLINE
from app.security import DB, Actor, digest, rate_limit

router = APIRouter(prefix="/application-executions")
EVENT = "form_checkpoint"
ACTIVE = {"inspected", "waiting", "review_ready"}


class Command(Strict):
    action: Literal["open", "complete", "return"]
    revision: UUID | None = None
    consent: bool = False
    answers: dict[str, str] = Field(default_factory=dict, max_length=20)


def latest(db, row):
    return db.scalar(
        sa.select(application_events.c.details)
        .where(
            application_events.c.candidate_id == row.candidate_id,
            application_events.c.application_id == row.id,
            application_events.c.event == EVENT,
        )
        .order_by(application_events.c.created_at.desc())
        .limit(1)
    )


def access(db, actor, row):
    url = row.manifest["destination"]["url"]
    if (
        os.getenv("PRIVATE_BROWSER_FORMS") != "true"
        or DESTINATION != OFFLINE
        or url not in REGISTRY
        or row.manifest["method"] != "manual"
        or row.state != "prepared"
        or row.approval
    ):
        raise HTTPException(403, "This application requires manual handoff")
    return browser.policy(actor, db)


def validate(db, actor, row):
    manifest = verify_current(db, actor, row)
    source = evidence(db, row.candidate_id)
    policy = configuration(db, row.candidate_id, "adaptive-browser")
    target = manifest["destination"]
    master = snapshot(db, row.candidate_id, "active-master-cv")
    revision = fingerprint(
        [
            row.manifest_key,
            master.version if master else None,
            source,
            asdict(capabilities(target["url"])),
            policy,
            configuration(db, row.candidate_id, "documents"),
            configuration(db, row.candidate_id, "jobs"),
        ]
    )
    return source, revision


def summary(db, actor, row):
    if row.manifest["destination"]["url"] not in REGISTRY:
        return {"state": "manual"}
    try:
        claims = access(db, actor, row)
    except HTTPException:
        return {"state": "disabled"}
    previous = latest(db, row)
    if not previous:
        return {"state": "available"}
    try:
        _, revision = validate(db, actor, row)
        if previous["inputs"] != revision:
            return {"state": "stale", "revision": previous["revision"]}
    except HTTPException:
        return {"state": "stale", "revision": previous["revision"]}
    if previous["state"] != "busy":
        try:
            live = browser.call("status", claims)
        except HTTPException:
            live = {}
        if live.get("session") != previous.get("session"):
            state = "interrupted" if previous["state"] in ACTIVE else previous["state"]
            return dict(previous, state=state, browser="closed")
        return dict(
            previous,
            browser=live["state"],
            challenge=bool(
                live.get("challenge") and os.getenv("PRIVATE_BROWSER_CHALLENGE") == "true"
            ),
        )
    return previous


@router.get("/{identifier}/form")
def read(identifier: UUID, actor: Actor, db: DB):
    return summary(db, actor, owned_application(db, actor, identifier))


def actions(db, actor, row, source, fields, answers):
    requested = {f["id"] for f in fields if f["action"] == "answer"}
    if set(answers) != requested or any(f["action"] == "resolve" for f in fields):
        raise HTTPException(409, "Resolve all required questions and documents first")
    result = {}
    for f in fields:
        key = f["id"]
        kind = f["purpose"]
        if f["action"] == "skip":
            continue
        if f["action"] == "attach":
            result[key] = dict(stage(db, actor, row.candidate_id, f["document"]), purpose=kind)
            continue
        if key in answers:
            value = answers[key].strip()
            if (
                not value
                or len(value)
                > min(
                    600,
                    f["constraints"].get("maxlength", 600)
                    if f["constraints"].get("maxlength", 0) > 0
                    else 600,
                )
                or not value.isprintable()
                or (f["options"] and value not in f["options"])
                or (
                    kind == "salary"
                    and (not re.fullmatch("[1-9][0-9]{0,6}", value) or int(value) > 1000000)
                )
            ):
                raise HTTPException(422, "Check your answer against the question and its options")
            if kind == "availability":
                try:
                    date.fromisoformat(value)
                except ValueError:
                    raise HTTPException(422, "Enter a valid start date") from None
            f["source"] = ["candidate · this application only"]
        else:
            value, ids = resolve(kind, source, row.manifest["destination"]["url"])
            if not value or ids != f["source"]:
                raise HTTPException(409, "Verified information changed")
        f["answer_key"] = digest(f"{row.id}:{f['label']}:{value}")
        result[key] = {"purpose": kind, "value": value}
    return result


def inspect(db, actor, row, source, observed, data, consent):
    if observed["state"] != "inspected":
        data["state"] = observed["state"]
        return
    fields, stats = interpret(db, actor, row, source, observed, consent and not data["ai"])
    if stats:
        data["ai"] = stats
    data.update(
        step=observed["step"],
        steps=observed["steps"],
        schema=observed["revision"],
        fields=fields,
        state="waiting"
        if any(f["action"] in {"answer", "resolve"} for f in fields)
        else "inspected",
    )


@router.post("/{identifier}/form")
def advance(identifier: UUID, body: Command, request: Request, actor: Actor, db: DB):
    started = monotonic()
    rate_limit(f"form:{actor.user_id}", 30, 60)
    row = owned_application(db, actor, identifier, lock=True)
    claims = access(db, actor, row)
    source, key = validate(db, actor, row)
    previous = latest(db, row)
    if str(body.revision or "") != (previous or {}).get("revision", ""):
        raise HTTPException(409, "Reload the latest preparation checkpoint")
    target = row.manifest["destination"]["url"]
    binding = dict(
        claims,
        application=str(identifier),
        package=str(row.package_id),
        manifest=key,
        portal=target,
    )
    if body.action == "return":
        if body.answers or not previous or previous["inputs"] != key:
            raise HTTPException(409, "Reopen the form")
        from app.private_browser import challenge_claims

        challenge_claims(db, actor, UUID(previous["session"]), identifier)
        data = previous
        payload = None
    elif body.action == "open":
        if (
            previous
            and previous["state"] in ACTIVE
            and browser.call("status", claims).get("session") == previous["session"]
        ):
            raise HTTPException(409, "Close the active browser before restarting")
        if body.answers:
            raise HTTPException(422, "Inspect the form before answering")
        decision = db.scalar(
            sa.select(decisions.c.result).where(
                decisions.c.id == UUID(row.manifest["assessment_id"]),
                decisions.c.candidate_id == row.candidate_id,
            )
        )
        data = {
            "inputs": key,
            "manifest": row.manifest_key,
            "package": str(row.package_id),
            "destination": target,
            "score": decision["score"],
            "language": decision["language"]["status"],
            "eligibility": decision["additional"]["status"],
            "ai": {},
            "completed": [],
            "fields": [],
            "duration_ms": 0,
            "state": "opening",
            "session": str(uuid4()),
        }
        payload = None
    else:
        if (
            not previous
            or previous["state"] not in {"waiting", "inspected"}
            or previous["inputs"] != key
        ):
            raise HTTPException(409, "Inspect the current application again")
        data = previous
        payload = {
            "revision": data["schema"],
            "actions": actions(db, actor, row, source, data["fields"], body.answers),
        }
    try:
        if payload is None:
            result = browser.call(
                "form-return" if body.action == "return" else "form-open", binding, data["session"]
            )
            inspect(db, actor, row, source, result, data, body.consent)
        else:
            result = browser.call("form-fill", binding, data["session"], payload=payload)
            data["state"] = result["state"]
            if result["state"] == "blocked":
                data["browser"] = "closed"
            if result["state"] in {"next", "conditional", "review_ready"}:
                if set(result["statuses"]) != set(payload["actions"]) or any(
                    result["statuses"][field["id"]]
                    != (
                        (
                            "synthetic_upload_confirmed"
                            if capabilities(target).synthetic_transfer
                            else "attached"
                        )
                        if field["action"] == "attach"
                        else "completed"
                    )
                    for field in data["fields"]
                    if field["id"] in payload["actions"]
                ):
                    raise HTTPException(503, "Incomplete browser validation")
                if result["state"] != "conditional":
                    data["completed"].extend(
                        dict(f, status=result["statuses"][f["id"]], step=data["step"])
                        for f in data["fields"]
                        if f["id"] in result["statuses"]
                    )
                if result["state"] == "review_ready":
                    data["fields"] = []
                    data["review_key"] = fingerprint([key, data["completed"]])
                else:
                    inspect(db, actor, row, source, result["next"], data, False)
            elif result["state"] == "validation_failed":
                data["errors"] = [
                    f["validation"] for f in result["next"]["fields"] if f["validation"]
                ]
        if validate(db, actor, row)[1] != key:
            data["state"] = "stale"
    except HTTPException as error:
        data["state"] = "busy" if error.status_code == 409 and payload is None else "interrupted"
        data["browser"] = "closed"
    data["revision"] = str(uuid4())
    data["duration_ms"] += round((monotonic() - started) * 1000)
    db.execute(
        application_events.insert().values(
            candidate_id=row.candidate_id, application_id=row.id, event=EVENT, details=data
        )
    )
    audit(db, request.state.correlation, "form." + data["state"], "application", actor, row.id)
    return data
