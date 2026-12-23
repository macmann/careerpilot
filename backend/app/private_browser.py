"""Private observation. No execution, submission or fixture grants are accepted."""

import hashlib
import json
import os
from secrets import token_urlsafe
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool
from websockets.asyncio.client import unix_connect
from websockets.exceptions import WebSocketException

from app.browser_api import relay_stream, ticket_key
from app.candidate import candidate, configuration, fingerprint
from app.candidate_schemas import Strict
from app.db import audit, config, engine, redis
from app.form_contract import MAX_BODY
from app.private_destination import approved_ip, document
from app.private_grants import DESTINATION, OFFLINE, SOCKET, sign
from app.security import COOKIE, DB, Actor, PlatformAdmin, actor_for, rate_limit

router = APIRouter()
ROOT = "/private-browser"
UNAVAILABLE = "Browser service unavailable"


def enabled():
    return not config.application_fixture_enabled and os.getenv("PRIVATE_BROWSER_ENABLED") == "true"


def policy(actor, db):
    owner = candidate(db, actor)
    settings = configuration(db, owner, "adaptive-browser")
    if (
        not enabled()
        or not owner
        or not settings["browser_enabled"]
        or os.getenv("PRIVATE_BROWSER_DESTINATION") != "display-check"
        or str(actor.user_id) not in os.getenv("PRIVATE_BROWSER_USERS", "").split(",")
    ):
        raise HTTPException(403, "Private browser access is unavailable for this account")
    if DESTINATION != OFFLINE:
        approved_ip()
    return {
        "candidate": str(owner),
        "workspace": str(actor.workspace_id),
        "login": str(actor.session_id),
        "duration": settings["max_session_seconds"],
        "idle": settings["idle_timeout_seconds"],
        "destination": DESTINATION,
    }


def call(op, claims=None, identifier=None, *, payload=None):
    if not enabled():
        raise HTTPException(503, UNAVAILABLE)
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=SOCKET),
            trust_env=False,
            base_url="http://runtime",
            timeout=2,
        ) as client:
            generation = client.get("/health").raise_for_status().json()["generation"]
            data = dict(claims or {}, session=str(identifier or uuid4()))
            if op == "start":
                data["document"] = document()
            raw = None
            if payload is not None:
                raw = json.dumps(payload, ensure_ascii=False).encode()
                if len(raw) > MAX_BODY:
                    raise HTTPException(413, "Preparation exceeds the private browser limit")
                data["body"] = hashlib.sha256(raw).hexdigest()
            token = sign(generation, op, **data)
            if op in {"observe", "challenge"}:
                return token
            response = client.post(
                "/v1/" + op,
                headers={"x-grant": token},
                content=raw,
                timeout=30
                if op in {"vacancy-read", "applicant", "start", "form-open", "form-fill"}
                else 7,
            )
            if response.status_code == 409:
                raise HTTPException(409, "The browser is busy or the session has ended")
            if response.status_code == 422:
                if op == "applicant":
                    raise HTTPException(422, "The employer form requires manual review")
                raise HTTPException(422, "Saved profile unavailable. Delete it and try again.")
            return response.raise_for_status().json()
    except (ValueError, KeyError, httpx.HTTPError):
        raise HTTPException(503, UNAVAILABLE) from None


@router.get("/platform/private-browser")
def capacity(actor: PlatformAdmin, db: DB):
    limits = configuration(db, candidate(db, actor), "adaptive-browser")
    result = {
        "enabled": enabled(),
        "destination": (
            "Offline display check"
            if DESTINATION == OFFLINE
            else urlsplit(DESTINATION).hostname or "Invalid"
        )
        if os.getenv("PRIVATE_BROWSER_DESTINATION") == "display-check"
        else "None",
        "duration": limits["max_session_seconds"],
        "idle": limits["idle_timeout_seconds"],
        "allowed": limits["browser_enabled"],
    }
    if not enabled():
        return dict(result, state="disabled")
    try:
        info = call("capacity")
    except HTTPException:
        return dict(result, state="unavailable")
    return dict(result, **info, state="busy" if info["active"] else "available")


@router.get(ROOT)
def status(actor: Actor, db: DB):
    if not enabled():
        return {"state": "unavailable"}
    try:
        claims = policy(actor, db)
        return dict(
            call("status", claims),
            host=urlsplit(DESTINATION).hostname if DESTINATION != OFFLINE else None,
        )
    except HTTPException as error:
        return {"state": "restricted" if error.status_code == 403 else "unavailable"}


class Open(Strict):
    destination: Literal["display-check"]


@router.post(ROOT + "/sessions")
def start(body: Open, request: Request, actor: Actor, db: DB):
    claims = policy(actor, db)
    rate_limit(f"private-start:{actor.user_id}", 6, 60)
    result = call("start", claims)
    audit(
        db,
        request.state.correlation,
        "browser.private_open",
        "private_browser",
        actor,
        UUID(result["session"]),
    )
    return result


@router.delete(ROOT + "/sessions/{identifier}")
def stop(identifier: UUID, request: Request, actor: Actor, db: DB):
    result = call("close", policy(actor, db), identifier)
    audit(
        db, request.state.correlation, "browser.private_close", "private_browser", actor, identifier
    )
    return result


@router.delete(ROOT + "/profile")
def delete(request: Request, actor: Actor, db: DB):
    result = call("delete", policy(actor, db))
    audit(db, request.state.correlation, "browser.private_delete", "private_browser", actor)
    return result


class Observation(Strict):
    mode: Literal["observe"]


def binding(claims, identifier):
    return f"private:{claims['workspace']}:{claims['candidate']}:{claims['login']}:{identifier}:{DESTINATION}:observe"


@router.post(ROOT + "/sessions/{identifier}/stream-ticket")
def ticket(identifier: UUID, body: Observation, actor: Actor, db: DB):
    claims = policy(actor, db)
    rate_limit(f"private-ticket:{actor.user_id}", 30, 60)
    if call("status", claims).get("session") != str(identifier):
        raise HTTPException(403, "Session unavailable")
    token = token_urlsafe(32)
    redis.set(ticket_key(token), binding(claims, identifier), ex=20)
    return {"ticket": token}


def authorize(cookie, identifier, token=None):
    with engine.begin() as db:
        actor = actor_for(db, cookie)
        if not actor or actor.must_change_password:
            raise HTTPException(403)
        claims = policy(actor, db)
        if (
            token is not None
            and redis.getdel(ticket_key(token)) != binding(claims, identifier).encode()
        ):
            raise HTTPException(403)
        return claims


class Challenge(Strict):
    application: UUID


def challenge_claims(db, actor, identifier, application):
    from app.agent_policy import get_agent
    from app.application_api import owned_application
    from app.form_api import access, latest, validate
    from app.form_contract import ORIGIN

    row = owned_application(db, actor, application)
    claims = access(db, actor, row)
    state = latest(db, row)
    agent = get_agent(db, row.candidate_id)
    if (
        os.getenv("PRIVATE_BROWSER_CHALLENGE") != "true"
        or not configuration(db, row.candidate_id, "adaptive-browser")["takeover_enabled"]
        or (agent and agent.state != "active")
        or not state
        or state["state"] != "auth_required"
        or state["destination"] != ORIGIN + "/apply/login"
        or state["session"] != str(identifier)
        or state["inputs"] != validate(db, actor, row)[1]
    ):
        raise HTTPException(403, "Control unavailable")
    return dict(
        claims,
        application=str(application),
        portal=state["destination"],
        manifest=state["inputs"],
        package=str(row.package_id),
    )


@router.post(ROOT + "/sessions/{identifier}/challenge-ticket")
def challenge_ticket(identifier: UUID, body: Challenge, request: Request, actor: Actor, db: DB):
    claims = challenge_claims(db, actor, identifier, body.application)
    rate_limit(f"challenge:{actor.user_id}", 10, 60)
    if call("status", claims).get("session") != str(identifier):
        raise HTTPException(409, "Session ended")
    token = token_urlsafe(32)
    redis.set(ticket_key(token), "challenge:" + fingerprint(claims) + ":" + str(identifier), ex=20)
    audit(
        db,
        request.state.correlation,
        "browser.challenge_requested",
        "application",
        actor,
        body.application,
    )
    return {"ticket": token}


def authorize_challenge(cookie, identifier, application, token=None):
    with engine.begin() as db:
        actor = actor_for(db, cookie)
        if not actor or actor.must_change_password:
            raise HTTPException(403)
        claims = challenge_claims(db, actor, identifier, application)
        if (
            token is not None
            and redis.getdel(ticket_key(token))
            != ("challenge:" + fingerprint(claims) + ":" + str(identifier)).encode()
        ):
            raise HTTPException(403)
        return claims


@router.websocket(ROOT + "/sessions/{identifier}/stream/control/{application}")
async def control(identifier: UUID, application: UUID, socket: WebSocket):
    await relay(identifier, socket, application)


@router.websocket(ROOT + "/sessions/{identifier}/stream/observe")
async def stream(identifier: UUID, socket: WebSocket):
    await relay(identifier, socket, None)


async def relay(identifier, socket, application):
    protocols = socket.scope.get("subprotocols", [])
    token = next((x[10:] for x in protocols if x.startswith("cp-ticket.")), "")
    cookie = socket.cookies.get(COOKIE, "")
    try:
        if (
            socket.headers.get("origin") != config.app_base_url
            or "binary" not in protocols
            or len(token) != 43
        ):
            return

        def check(ticket=None):
            return (
                authorize_challenge(cookie, identifier, application, ticket)
                if application
                else authorize(cookie, identifier, ticket)
            )

        op = "challenge" if application else "observe"
        claims = await run_in_threadpool(check, token)
        grant = await run_in_threadpool(call, op, claims, identifier)
        async with unix_connect(
            SOCKET,
            uri="ws://runtime/" + op,
            additional_headers={"x-grant": grant},
            max_size=65536,
            open_timeout=6,
            close_timeout=2,
        ) as upstream:
            await socket.accept(subprotocol="binary")
            await relay_stream(socket, upstream, claims, check)
    except (HTTPException, OSError, WebSocketException, RedisError, sa.exc.SQLAlchemyError):
        pass
    finally:
        try:
            await socket.close(code=1008)
        except (RuntimeError, WebSocketDisconnect):
            pass
