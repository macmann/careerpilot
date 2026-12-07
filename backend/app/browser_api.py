"""Authenticated browser review for the controlled Playwright route."""

from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field

from app.application_adapters import FIXTURE_ENDPOINT
from app.application_api import current_manifest, owned_application
from app.application_models import browser_sessions
from app.candidate import candidate, fingerprint, scope
from app.candidate_schemas import Strict
from app.db import audit, config, now, redis
from app.document_store import owned_row
from app.security import DB, Actor, rate_limit

router = APIRouter()
LIVE = {"observing", "paused", "takeover"}
LEASE = timedelta(minutes=10)


class BrowserStart(Strict):
    application_id: UUID


class BrowserInput(Strict):
    x: int | None = Field(default=None, ge=0, lt=1100)
    y: int | None = Field(default=None, ge=0, lt=720)
    text: str | None = Field(default=None, min_length=1, max_length=250)
    key: Literal["Tab", "Enter", "Backspace", "Escape", "ArrowDown", "ArrowUp"] | None = None


def view_session(row):
    expired = row.expires_at <= now() and row.state in LIVE
    return {**dict(row), "state": "expired" if expired else row.state}


def require_enabled():
    if not config.application_fixture_enabled:
        raise HTTPException(
            409, "Interactive review is available only in the controlled fixture environment"
        )


def lookup(db, actor, identifier, lock=False):
    return owned_row(
        db, browser_sessions, candidate(db, actor, lock=lock), identifier, "Browser session"
    )


def runtime(method, path, data=None):
    try:
        with httpx.Client(timeout=12, trust_env=False, follow_redirects=False) as client:
            response = client.request(
                method,
                FIXTURE_ENDPOINT + "/v1/session" + path,
                json=data,
                headers={"Authorization": f"Bearer {config.app_secret_key.get_secret_value()}"},
            )
            if response.status_code in {404, 409}:
                raise HTTPException(409, "The browser session expired or its controller is busy")
            response.raise_for_status()
            return response
    except httpx.HTTPError:
        raise HTTPException(503, "The browser worker did not respond") from None


def assert_live(row):
    if row.state not in LIVE or row.expires_at <= now():
        raise HTTPException(409, "The browser session is inactive")


@router.get("/browser/settings")
def settings(actor: Actor):
    return {"interactive_fixture_enabled": config.application_fixture_enabled, "lease_minutes": 10}


@router.get("/browser/sessions")
def list_sessions(actor: Actor, db: DB):
    rows = db.execute(
        sa.select(browser_sessions)
        .where(scope(browser_sessions, candidate(db, actor)))
        .order_by(browser_sessions.c.created_at.desc())
        .limit(20)
    ).mappings()
    return [view_session(row) for row in rows]


@router.post("/browser/sessions", status_code=201)
def start(data: BrowserStart, request: Request, actor: Actor, db: DB):
    require_enabled()
    rate_limit(f"browser-start:{actor.user_id}", 20, 3600)
    application = owned_application(db, actor, data.application_id, lock=True)
    if application.state not in {"prepared", "approved", "needs_input"}:
        raise HTTPException(409, "Only draft application sessions can be inspected")
    manifest = application.manifest
    if manifest["method"] != "fixture_playwright":
        raise HTTPException(409, "This application method does not provide an interactive session")
    # Drafts with unanswered screening questions may be inspected.
    if fingerprint(current_manifest(db, actor, application)) != application.manifest_key:
        raise HTTPException(409, "The reviewed application inputs changed")
    db.execute(
        browser_sessions.update()
        .where(
            browser_sessions.c.application_id == application.id,
            browser_sessions.c.state.in_(LIVE),
            browser_sessions.c.expires_at <= now(),
        )
        .values(state="expired")
    )
    existing = db.scalar(
        sa.select(browser_sessions.c.id).where(
            browser_sessions.c.application_id == application.id,
            browser_sessions.c.state.in_(LIVE),
        )
    )
    if existing:
        return view_session(lookup(db, actor, existing))
    row = (
        db.execute(
            browser_sessions.insert()
            .values(
                candidate_id=application.candidate_id,
                application_id=application.id,
                state="observing",
                expires_at=now() + LEASE,
            )
            .returning(browser_sessions)
        )
        .mappings()
        .one()
    )
    vacancy = urlsplit(manifest["destination"]["url"]).path.rsplit("/", 1)[-1]
    runtime("POST", f"/{row.id}/start", {"vacancy": vacancy})
    audit(db, request.state.correlation, "browser.observing", "browser_session", actor, row.id)
    return view_session(row)


@router.post("/browser/sessions/{identifier}/restart")
def restart(identifier: UUID, request: Request, actor: Actor, db: DB):
    require_enabled()
    rate_limit(f"browser-start:{actor.user_id}", 20, 3600)
    row = lookup(db, actor, identifier, lock=True)
    if view_session(row)["state"] not in {"stopped", "expired"}:
        raise HTTPException(409, "Stop the review browser before restarting it")
    application = owned_application(db, actor, row.application_id)
    if application.state not in {"needs_input", "prepared", "approved"}:
        raise HTTPException(409, "The application is no longer open for browser review")
    if fingerprint(current_manifest(db, actor, application)) != application.manifest_key:
        raise HTTPException(409, "The reviewed application inputs changed")
    now_at = now()
    db.execute(
        browser_sessions.update()
        .where(
            browser_sessions.c.application_id == row.application_id,
            browser_sessions.c.state.in_(LIVE),
            browser_sessions.c.expires_at <= now_at,
        )
        .values(state="expired")
    )
    if db.scalar(
        sa.select(
            sa.exists().where(
                browser_sessions.c.application_id == row.application_id,
                browser_sessions.c.state.in_(LIVE),
            )
        )
    ):
        raise HTTPException(409, "Another review session is already active")
    vacancy = urlsplit(application.manifest["destination"]["url"]).path.rsplit("/", 1)[-1]
    runtime("POST", f"/{identifier}/start", {"vacancy": vacancy})
    db.execute(
        browser_sessions.update()
        .where(browser_sessions.c.id == identifier)
        .values(
            state="observing",
            expires_at=now_at + LEASE,
        )
    )
    audit(db, request.state.correlation, "browser.restarted", "browser_session", actor, identifier)
    return view_session(lookup(db, actor, identifier))


def ticket_key(token):
    return "application-browser-ticket:" + sha256(token.encode()).hexdigest()


def ticket_value(actor, row):
    return f"{actor.session_id}:{row.id}:{row.expires_at.isoformat()}"


def require_ticket(request, actor, row):
    supplied = request.headers.get("x-browser-ticket", "")
    if len(supplied) != 43 or redis.get(ticket_key(supplied)) != ticket_value(actor, row).encode():
        raise HTTPException(403, "Refresh the browser access ticket")


def assert_reviewable(db, actor, row):
    assert_live(row)
    application = owned_application(db, actor, row.application_id)
    if application.state not in {"needs_input", "prepared", "approved"}:
        raise HTTPException(409, "The application is no longer open for browser review")


@router.post("/browser/sessions/{identifier}/access-ticket")
def access_ticket(identifier: UUID, actor: Actor, db: DB):
    require_enabled()
    row = lookup(db, actor, identifier)
    assert_reviewable(db, actor, row)
    rate_limit(f"browser-ticket:{actor.user_id}", 120, 3600)
    token = token_urlsafe(32)
    redis.set(ticket_key(token), ticket_value(actor, row), ex=60)
    return {"ticket": token, "expires_in": 60}


@router.get("/browser/sessions/{identifier}/frame")
def frame(identifier: UUID, request: Request, actor: Actor, db: DB):
    require_enabled()
    row = lookup(db, actor, identifier)
    assert_reviewable(db, actor, row)
    require_ticket(request, actor, row)
    rate_limit(f"browser-frame:{identifier}", 100, 60)
    result = runtime("GET", f"/{identifier}/frame")
    return Response(result.content, media_type="image/png")


@router.post("/browser/sessions/{identifier}/input")
def send_input(identifier: UUID, data: BrowserInput, request: Request, actor: Actor, db: DB):
    require_enabled()
    row = lookup(db, actor, identifier, lock=True)
    assert_reviewable(db, actor, row)
    require_ticket(request, actor, row)
    if row.state != "takeover":
        raise HTTPException(409, "Take control before sending browser input")
    runtime("POST", f"/{identifier}/input", data.model_dump(exclude_none=True))
    return {"accepted": True}


@router.post("/browser/sessions/{identifier}/{command}")
def control(
    identifier: UUID,
    command: Literal["pause", "takeover", "resume", "stop"],
    request: Request,
    actor: Actor,
    db: DB,
):
    require_enabled()
    row = lookup(db, actor, identifier, lock=True)
    if row.state == "deleted":
        raise HTTPException(409, "The browser profile was cleared")
    if command != "stop":
        assert_reviewable(db, actor, row)
    if command == "resume":
        application = owned_application(db, actor, row.application_id)
        if fingerprint(current_manifest(db, actor, application)) != application.manifest_key:
            raise HTTPException(409, "The reviewed application inputs changed")
    state = {"pause": "paused", "takeover": "takeover", "resume": "observing", "stop": "stopped"}[
        command
    ]
    runtime("POST", f"/{identifier}/{command}")
    db.execute(browser_sessions.update().where(browser_sessions.c.id == row.id).values(state=state))
    audit(db, request.state.correlation, f"browser.{state}", "browser_session", actor, row.id)
    return {"state": state}


@router.delete("/browser/sessions/{identifier}/profile")
def delete_profile(identifier: UUID, request: Request, actor: Actor, db: DB):
    require_enabled()
    row = lookup(db, actor, identifier, lock=True)
    if row.state in LIVE and row.expires_at > now():
        raise HTTPException(409, "Stop the browser before clearing its profile")
    runtime("DELETE", f"/{identifier}/profile")
    db.execute(
        browser_sessions.update().where(browser_sessions.c.id == row.id).values(state="deleted")
    )
    audit(
        db, request.state.correlation, "browser.profile_deleted", "browser_session", actor, row.id
    )
    return {"deleted": True}
