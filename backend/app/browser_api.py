"""Authenticated browser review for the controlled Playwright route."""

import asyncio
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import Field
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from app.application_adapters import FIXTURE_ENDPOINT
from app.application_api import current_manifest, owned_application, transition
from app.application_models import browser_sessions
from app.candidate import candidate, configuration, fingerprint, scope, version
from app.candidate_schemas import AdaptiveBrowser, Strict
from app.db import audit, config, engine, now, redis
from app.document_store import owned_row
from app.security import COOKIE, DB, Actor, actor_for, rate_limit

router = APIRouter()
LIVE = {"observing", "paused", "takeover", "running", "pause_requested"}


class BrowserStart(Strict):
    application_id: UUID
    profile_id: UUID | None = None


class BrowserProfilePreference(Strict):
    profile_id: UUID | None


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


def runtime(method, path, data=None, *, timeout=12):
    try:
        with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False) as client:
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


def live_capacity():
    if not config.application_fixture_enabled:
        return {"limit": 0, "available": 0, "status": "disabled"}
    try:
        value = runtime("GET", "/capacity", timeout=2).json()
    except HTTPException:
        return {"limit": 1, "available": 0, "status": "unavailable"}
    return {**value, "status": "available" if value["available"] else "busy"}


@router.get("/browser/settings")
def settings(actor: Actor, db: DB):
    policy = AdaptiveBrowser.model_validate(
        configuration(db, candidate(db, actor), "adaptive-browser")
    )
    return {
        "interactive_fixture_enabled": config.application_fixture_enabled,
        "lease_minutes": policy.max_session_seconds / 60,
        "default_profile_id": policy.default_profile_id,
    }


@router.get("/browser/sessions")
def list_sessions(actor: Actor, db: DB):
    rows = db.execute(
        sa.select(browser_sessions)
        .where(scope(browser_sessions, candidate(db, actor)))
        .order_by(browser_sessions.c.created_at.desc())
        .limit(20)
    ).mappings()
    return [view_session(row) for row in rows]


def profile_source(db, owner, identifier):
    row = (
        db.execute(
            sa.select(browser_sessions).where(
                scope(browser_sessions, owner),
                browser_sessions.c.id == identifier,
                browser_sessions.c.state != "deleted",
                sa.or_(
                    browser_sessions.c.profile_id == browser_sessions.c.id,
                    sa.and_(
                        browser_sessions.c.profile_id.is_(None),
                        browser_sessions.c.authenticated_at.is_not(None),
                    ),
                ),
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Saved browser profile not found")
    return row.id


def review_options(db, owner, vacancy, profile=None):
    policy = AdaptiveBrowser.model_validate(configuration(db, owner, "adaptive-browser"))
    return {
        "vacancy": vacancy,
        "max_session_seconds": policy.max_session_seconds,
        "idle_timeout_seconds": policy.idle_timeout_seconds,
        **({"profile_id": str(profile_source(db, owner, profile))} if profile else {}),
    }


@router.put("/browser/default-profile")
def default_profile(data: BrowserProfilePreference, request: Request, actor: Actor, db: DB):
    require_enabled()
    owner = candidate(db, actor, lock=True)
    if not owner:
        raise HTTPException(409, "Set up your candidate profile first")
    if data.profile_id:
        profile_source(db, owner, data.profile_id)
    policy = AdaptiveBrowser.model_validate(configuration(db, owner, "adaptive-browser"))
    payload = policy.model_copy(update={"default_profile_id": data.profile_id}).model_dump(
        mode="json"
    )
    version(db, owner, "adaptive-browser", payload)
    audit(
        db,
        request.state.correlation,
        "browser.default_profile_changed",
        "browser_profile",
        actor,
        data.profile_id,
    )
    return {"profile_id": data.profile_id}


@router.post("/browser/sessions", status_code=201)
def start(data: BrowserStart, request: Request, actor: Actor, db: DB):
    require_enabled()
    rate_limit(f"browser-start:{actor.user_id}", 20, 3600)
    application = owned_application(db, actor, data.application_id, lock=True)
    if application.state not in {"prepared", "approved", "needs_input", "auth_required"}:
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
    policy = AdaptiveBrowser.model_validate(
        configuration(db, application.candidate_id, "adaptive-browser")
    )
    selected = data.profile_id or policy.default_profile_id
    vacancy = urlsplit(manifest["destination"]["url"]).path.rsplit("/", 1)[-1]
    options = review_options(db, application.candidate_id, vacancy, selected)
    row = (
        db.execute(
            browser_sessions.insert()
            .values(
                candidate_id=application.candidate_id,
                application_id=application.id,
                state="observing",
                expires_at=now() + timedelta(seconds=options["max_session_seconds"]),
            )
            .returning(browser_sessions)
        )
        .mappings()
        .one()
    )
    runtime("POST", f"/{row.id}/start", options)
    db.execute(
        browser_sessions.update()
        .where(browser_sessions.c.id == row.id)
        .values(
            profile_id=selected or row.id,
        )
    )
    audit(db, request.state.correlation, "browser.observing", "browser_session", actor, row.id)
    return view_session(lookup(db, actor, row.id))


@router.post("/browser/sessions/{identifier}/restart")
def restart(identifier: UUID, request: Request, actor: Actor, db: DB):
    require_enabled()
    rate_limit(f"browser-start:{actor.user_id}", 20, 3600)
    row = lookup(db, actor, identifier, lock=True)
    if view_session(row)["state"] not in {"stopped", "expired"}:
        raise HTTPException(409, "Stop the review browser before restarting it")
    application = owned_application(db, actor, row.application_id)
    if application.state not in {
        "needs_input",
        "prepared",
        "approved",
        "auth_required",
    }:
        raise HTTPException(409, "The application is no longer open for browser review")
    if application.manifest["method"] != "fixture_playwright":
        raise HTTPException(409, "Queue browser preparation to reopen this application")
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
    selected = row.profile_id if row.profile_id != row.id else None
    options = review_options(db, row.candidate_id, vacancy, selected)
    runtime("POST", f"/{identifier}/start", options)
    db.execute(
        browser_sessions.update()
        .where(browser_sessions.c.id == identifier)
        .values(
            state="observing",
            expires_at=now_at + timedelta(seconds=options["max_session_seconds"]),
            profile_id=row.profile_id or row.id,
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
    if application.state not in {
        "needs_input",
        "prepared",
        "approved",
        "auth_required",
        "preparing",
        "paused",
    }:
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


class StreamMode(Strict):
    mode: Literal["observe", "control"]


@router.post("/browser/sessions/{identifier}/stream-ticket")
def stream_ticket(identifier: UUID, body: StreamMode, actor: Actor, db: DB):
    require_enabled()
    row = lookup(db, actor, identifier, lock=True)
    assert_reviewable(db, actor, row)
    if not stream_mode(row, body.mode):
        raise HTTPException(409, "Change the browser control mode first")
    rate_limit(f"browser-ticket:{actor.user_id}", 120, 3600)
    token = token_urlsafe(32)
    redis.set(ticket_key(token), stream_grant(actor, row, body.mode), ex=30)
    return {"ticket": token, "expires_in": 30}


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
    if command == "takeover" and not configuration(db, row.candidate_id, "adaptive-browser").get(
        "takeover_enabled", True
    ):
        raise HTTPException(409, "Human takeover is disabled in browser settings")
    if row.state in {"headless", "pause_requested"} or (
        row.state == "running" and command not in {"pause", "takeover"}
    ):
        raise HTTPException(409, "Wait for the browser to reach its preparation checkpoint")
    application = owned_application(db, actor, row.application_id)
    if command == "resume" and (
        fingerprint(current_manifest(db, actor, application)) != application.manifest_key
    ):
        raise HTTPException(409, "The reviewed application inputs changed")
    state = {"pause": "paused", "takeover": "takeover", "resume": "observing", "stop": "stopped"}[
        command
    ]
    if row.state not in {"running", "pause_requested"}:
        redis.set(stream_epoch(identifier), token_urlsafe(16), ex=660)
    outcome = runtime("POST", f"/{identifier}/{command}")
    if row.state in {"running", "pause_requested"}:
        state = "pause_requested"
    if application.state == "paused" and command in {"resume", "stop"}:
        if command == "resume":
            runtime("POST", f"/{identifier}/stop")
            valid = outcome.json().get("destination_valid", False)
            transition(
                db,
                request,
                actor,
                application,
                "queued" if valid else "blocked",
                approval=None,
                preparation_only=True,
                browser_prepared_key=None,
                queued_at=now(),
                detail={
                    "reason": (
                        "Recheck the application in the browser before requesting approval"
                        if valid
                        else "The browser left the controlled application page"
                    )
                },
            )
        state = "stopped"
    changes = {"state": state}
    if (
        command == "resume"
        and application.state == "auth_required"
        and outcome.json().get("authenticated")
    ):
        changes["authenticated_at"] = now()
        if application.preparation_only:
            runtime("POST", f"/{identifier}/stop")
            state = "stopped"
            changes["state"] = state
        transition(
            db,
            request,
            actor,
            application,
            "queued" if application.preparation_only else "prepared",
            queued_at=now(),
            approval=None,
            detail={
                "reason": "Controlled browser sign-in verified. Review the application before submitting."
            },
        )
    elif command == "resume" and urlsplit(
        application.manifest["destination"]["url"]
    ).path.startswith("/jobs/auth-"):
        changes["authenticated_at"] = now() if outcome.json().get("authenticated") else None
    db.execute(browser_sessions.update().where(browser_sessions.c.id == row.id).values(**changes))
    audit(db, request.state.correlation, f"browser.{state}", "browser_session", actor, row.id)
    return {"state": state}


@router.delete("/browser/sessions/{identifier}/profile")
def delete_profile(identifier: UUID, request: Request, actor: Actor, db: DB):
    require_enabled()
    row = lookup(db, actor, identifier, lock=True)
    if row.state in LIVE and row.expires_at > now():
        raise HTTPException(409, "Stop the browser before clearing its profile")
    if row.profile_id in {None, row.id}:
        runtime("DELETE", f"/{identifier}/profile")
        policy = AdaptiveBrowser.model_validate(
            configuration(db, row.candidate_id, "adaptive-browser")
        )
        if policy.default_profile_id == row.id:
            version(
                db,
                row.candidate_id,
                "adaptive-browser",
                policy.model_copy(update={"default_profile_id": None}).model_dump(mode="json"),
            )
    db.execute(
        browser_sessions.update().where(browser_sessions.c.id == row.id).values(state="deleted")
    )
    audit(
        db, request.state.correlation, "browser.profile_deleted", "browser_session", actor, row.id
    )
    return {"deleted": True}


def stream_mode(row, mode):
    return row.state in (
        {"observing", "paused", "running", "pause_requested"} if mode == "observe" else {"takeover"}
    )


def stream_epoch(identifier):
    return f"careerpilot:browser-stream-epoch:{identifier}"


def stream_grant(actor, row, mode):
    epoch = redis.get(stream_epoch(row.id)) or b""
    return f"{ticket_value(actor, row)}:{mode}:{epoch.decode()}"


def authorize_stream(cookie, identifier, mode, token=None):
    if not config.application_fixture_enabled:
        raise HTTPException(403, "Browser streaming is unavailable")
    with engine.begin() as db:
        actor = actor_for(db, cookie)
        if not actor or actor.must_change_password:
            raise HTTPException(403, "Sign in to view the browser")
        row = lookup(db, actor, identifier, lock=token is not None)
        assert_reviewable(db, actor, row)
        if mode == "control" and not configuration(db, row.candidate_id, "adaptive-browser").get(
            "takeover_enabled", True
        ):
            raise HTTPException(403, "Human takeover is disabled")
        if not stream_mode(row, mode):
            raise HTTPException(403, "Browser control changed")
        expected = stream_grant(actor, row, mode)
        if token is not None and redis.getdel(ticket_key(token)) != expected.encode():
            raise HTTPException(403, "The browser ticket expired or was already used")
        return expected


def release_control(identifier, grant):
    with engine.begin() as db:
        row = (
            db.execute(
                sa.select(browser_sessions)
                .where(
                    browser_sessions.c.id == identifier,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        epoch = redis.get(stream_epoch(identifier)) or b""
        if (
            not row
            or row.state != "takeover"
            or not grant.endswith(
                f":{row.id}:{row.expires_at.isoformat()}:control:{epoch.decode()}"
            )
        ):
            return
        redis.set(stream_epoch(identifier), token_urlsafe(16), ex=660)
        try:
            runtime("POST", f"/{identifier}/pause")
        except HTTPException:
            pass
        db.execute(
            browser_sessions.update()
            .where(browser_sessions.c.id == identifier)
            .values(state="paused")
        )


@router.websocket("/browser/sessions/{identifier}/stream/{mode}")
async def stream(identifier: UUID, mode: Literal["observe", "control"], socket: WebSocket):
    protocols = socket.scope.get("subprotocols", [])
    token = next(
        (value.removeprefix("cp-ticket.") for value in protocols if value.startswith("cp-ticket.")),
        "",
    )
    if (
        socket.headers.get("origin") != config.app_base_url
        or "binary" not in protocols
        or len(token) != 43
    ):
        await socket.close(code=1008)
        return
    cookie = socket.cookies.get(COOKIE, "")
    connected = False
    try:
        grant = await run_in_threadpool(authorize_stream, cookie, identifier, mode, token)
        address = f"{FIXTURE_ENDPOINT.replace('http://', 'ws://', 1)}/v1/session/{identifier}/stream/{mode}"
        async with connect(
            address,
            proxy=None,
            max_size=65536,
            open_timeout=6,
            additional_headers={
                "Authorization": f"Bearer {config.app_secret_key.get_secret_value()}"
            },
        ) as upstream:
            await socket.accept(subprotocol="binary")
            connected = True

            async def upload():
                while True:
                    data = await socket.receive_bytes()
                    if len(data) > 65536:
                        return
                    await upstream.send(data)

            async def download():
                async for data in upstream:
                    if not isinstance(data, bytes):
                        return
                    await socket.send_bytes(data)

            async def revalidate():
                while True:
                    await asyncio.sleep(2)
                    if await run_in_threadpool(authorize_stream, cookie, identifier, mode) != grant:
                        return

            tasks = [asyncio.create_task(fn()) for fn in (upload, download, revalidate)]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except (HTTPException, OSError, WebSocketException, RedisError, sa.exc.SQLAlchemyError):
        pass
    finally:
        if connected and mode == "control":
            try:
                await run_in_threadpool(release_control, identifier, grant)
            except (RedisError, sa.exc.SQLAlchemyError):
                pass
        try:
            await socket.close(code=1008)
        except (RuntimeError, WebSocketDisconnect):
            pass
