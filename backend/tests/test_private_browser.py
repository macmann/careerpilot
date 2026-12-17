"""Private observation must never inherit fixture or other account authority."""

# ruff: noqa: F811
from uuid import uuid4

import pytest
from fastapi import HTTPException
from test_foundation import account, client, login, migrated  # noqa: F401

from app import private_browser as api
from app import private_grants as wire
from app.db import config, engine
from app.models import users
from app.security import COOKIE

ROOT = "/api/v1/private-browser"
OPEN = {"destination": "display-check"}


def test_default_and_scope(client, account, monkeypatch):
    monkeypatch.delenv("PRIVATE_BROWSER_ENABLED", raising=False)
    assert client.post(ROOT + "/sessions", json=OPEN).status_code == 401
    email, first, _ = account(platform=False)
    headers = login(client, email)
    assert client.post(
        "/api/v1/profile/knowledge/skills", headers=headers, json={"value": {"name": "Python"}}
    ).is_success
    assert client.get(ROOT).json() == {"state": "unavailable"}
    assert client.get("/api/v1/platform/private-browser").status_code == 403

    def open_session(body):
        return client.post(ROOT + "/sessions", headers=headers, json=body)

    assert open_session(OPEN).status_code == 403
    monkeypatch.setenv("PRIVATE_BROWSER_ENABLED", "true")
    monkeypatch.setenv("PRIVATE_BROWSER_DESTINATION", "display-check")
    assert open_session(OPEN).status_code == 403
    monkeypatch.setenv("PRIVATE_BROWSER_USERS", str(first))
    assert open_session({"destination": "https://example.org"}).status_code == 422
    assert open_session(dict(OPEN, profile_id=str(uuid4()))).status_code == 422
    assert client.post(ROOT + "/sessions", json=OPEN).status_code == 403
    monkeypatch.setattr(api, "SOCKET", "/nonexistent/absent.sock")
    assert open_session(OPEN).status_code == 503
    monkeypatch.setattr(config, "application_fixture_enabled", True)
    assert open_session(OPEN).status_code == 403
    monkeypatch.setattr(config, "application_fixture_enabled", False)
    identifier = uuid4()
    owners = []

    def runtime(op, claims=None, identifier_arg=None):
        owners.append(wire.profile(claims))
        if owners[-1] != owners[0]:
            return {"state": "busy"}
        return {"session": str(identifier), "state": "ready"}

    monkeypatch.setattr(api, "call", runtime)
    assert open_session(OPEN).is_success
    path = f"{ROOT}/sessions/{identifier}/stream-ticket"

    def ticket(mode="observe"):
        return client.post(path, headers=headers, json={"mode": mode})

    assert ticket("control").status_code == 422
    token = ticket().json()["ticket"]
    cookie = client.cookies[COOKIE]
    api.authorize(cookie, identifier, token)
    with pytest.raises(HTTPException):
        api.authorize(cookie, identifier, token)
    with pytest.raises(HTTPException):
        api.authorize(cookie, uuid4(), ticket().json()["ticket"])
    with engine.begin() as db:
        db.execute(users.update().where(users.c.id == first).values(status="disabled"))
    with pytest.raises(HTTPException):
        api.authorize(cookie, identifier)
    email, second, _ = account(platform=False)
    headers = login(client, email)
    assert client.post(
        "/api/v1/profile/knowledge/skills", headers=headers, json={"value": {"name": "Python"}}
    ).is_success
    monkeypatch.setenv("PRIVATE_BROWSER_USERS", str(second))
    assert ticket().status_code == 403
    assert client.delete(ROOT + "/profile", headers=headers).is_success
    assert owners[0] != owners[-1]
    cookie = client.cookies[COOKIE]
    assert client.post("/api/v1/auth/logout", headers=headers).is_success
    with pytest.raises(HTTPException):
        api.authorize(cookie, identifier)


def test_runtime_grants(monkeypatch):
    monkeypatch.setenv("PRIVATE_BROWSER_KEY", "ac" * 32)
    verifier = wire.Grants()
    claims = {k: str(uuid4()) for k in ("workspace", "candidate", "login", "session")}
    claims["destination"] = wire.DESTINATION

    def issue():
        return wire.sign(verifier.generation, "start", **claims)

    token = issue()
    verifier.verify(token, "start")
    for grant, op in [(token, "start"), (issue(), "observe"), ("invalid", "start")]:
        with pytest.raises(ValueError):
            verifier.verify(grant, op)
    with pytest.raises(ValueError):
        wire.Grants().verify(issue(), "start")
    for url in (
        "http://127.1",
        "https://postgres",
        "file:///etc/passwd",
        "https://[::1]",
        "https://example.org",
    ):
        with pytest.raises(ValueError):
            verifier.verify(
                wire.sign(verifier.generation, "start", **dict(claims, destination=url)), "start"
            )
    token = issue()
    monkeypatch.setattr(wire.time, "time", lambda: 10**10)
    with pytest.raises(ValueError):
        verifier.verify(token, "start")


def test_pinned_document(monkeypatch):
    import hashlib

    import httpx

    from app import private_destination as broker

    text = b"<h1>Display</h1>"
    monkeypatch.setattr(
        broker, "DESTINATION", "https://pilot.example.org/.well-known/jobrovo-display.html"
    )
    monkeypatch.setenv("PRIVATE_BROWSER_IPV4", "93.184.216.34")
    monkeypatch.setenv("PRIVATE_BROWSER_SHA256", hashlib.sha256(text).hexdigest())
    with pytest.raises(HTTPException):
        broker.approved_ip()
    monkeypatch.setenv("PRIVATE_BROWSER_EGRESS_VERIFIED", "true")
    for address in (
        "127.0.0.1",
        "127.1",
        "0x7f000001",
        "169.254.169.254",
        "10.2.3.4",
        "::1",
        "fc00::1",
        "203.0.113.1",
        "postgres",
        "redis",
        "168.63.129.16",
        "224.0.0.1",
    ):
        monkeypatch.setenv("PRIVATE_BROWSER_IPV4", address)
        with pytest.raises(HTTPException):
            broker.approved_ip()
    monkeypatch.setenv("PRIVATE_BROWSER_IPV4", "93.184.216.34")
    requests = []

    def responder(request):
        requests.append(request)
        assert request.url.host == "93.184.216.34"
        assert request.method == "GET" and request.extensions["sni_hostname"] == "pilot.example.org"
        assert request.headers["host"] == "pilot.example.org"
        assert not {"authorization", "cookie", "x-grant", "x-csrf-token"}.intersection(
            request.headers
        )
        return httpx.Response(
            code,
            headers={"content-type": "text/html", "location": "http://127.0.0.1/"},
            stream=httpx.ByteStream(payload),
        )

    constructor = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: constructor(**kw, transport=httpx.MockTransport(responder)),
    )
    for code, payload in [(302, text), (200, b"changed"), (200, b"x" * 2049)]:
        with pytest.raises(HTTPException):
            broker.document()
    code, payload = 200, text
    assert broker.document() == text.decode()
    assert len(requests) == 4
