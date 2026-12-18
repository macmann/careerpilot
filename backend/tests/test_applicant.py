"""Contract transport is intercepted before any external socket opens."""

# ruff: noqa: F811
import hashlib
import os
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from test_applications import ready_package, setup_candidate
from test_forms import enable
from test_foundation import account, client, login, migrated  # noqa: F401

from app import applicant_transport as applicant
from app import private_browser
from app.agent_models import agents
from app.agent_policy import AgentPolicy
from app.agent_service import advance_applications
from app.application_models import applications
from app.application_worker import execute, owner_for
from app.db import engine, redis

ROOT = "/api/v1"
URL = "https://careers.example.invalid/jobs/finance/apply"
HTML = """<form method="post" enctype="multipart/form-data">
<label>Vollständiger Name<input type="text" name="name" required></label>
<label>E-Mail<input type="email" name="email" required></label>
<label>Lebenslauf<input type="file" name="resume" required></label>
<button type="submit">Bewerben</button></form>"""
SITE = {
    "url": URL,
    "title": "Finance analyst",
    "employer": "Example AG",
    "city": "Berlin",
    "country": "DE",
    "employment": "full-time",
    "sha256": hashlib.sha256(HTML.encode()).hexdigest(),
}
POLICY = {
    "role": "Finance analyst",
    "city": "Berlin",
    "employment": "full-time",
    "minimum": 90,
    "daily": 1,
    "pending": 3,
}
REGISTRY = {
    "enabled": True,
    "supervised": True,
    "autonomous": True,
    "permission_reference": "controlled-only",
    "destinations": [SITE],
}


def rights(c, factory):
    result = setup_candidate(c, factory)
    assert c.post(
        ROOT + "/profile/knowledge/work-authorization",
        headers=result[0],
        json={"value": {"country": "DE", "status": "authorized", "sponsorship_required": False}},
    ).is_success
    return result


def gates(mp):
    for k in applicant.gates():
        mp.setenv("APPLICANT_" + k.upper(), "true")
    mp.setenv("APPLICANT_HOST", "careers.example.invalid")
    mp.setenv("APPLICANT_IPV4", "93.184.216.34")


def test_pins(monkeypatch):
    monkeypatch.delenv("APPLICANT_CONNECT", raising=False)
    with pytest.raises(HTTPException):
        applicant.pin(URL)
    gates(monkeypatch)
    for url in [
        URL + ":80",
        URL + "?x=1",
        URL.replace("https", "http"),
        URL.replace("finance", ".."),
        URL.replace("careers", "malicious"),
        URL + "#a",
    ]:
        with pytest.raises(HTTPException):
            applicant.pin(url)
    for ip in ["127.0.0.1", "169.254.169.254", "10.0.1.1", "::1", "224.0.0.1"]:
        monkeypatch.setenv("APPLICANT_IPV4", ip)
        with pytest.raises(HTTPException):
            applicant.pin(URL)


@pytest.mark.skipif(not os.getenv("FORM_TEST_SOCKET"), reason="requires isolated Chromium")
@pytest.mark.parametrize(
    "case",
    [
        "success",
        "uncertain",
        "revoke",
        "changed",
        "stop",
        "threshold",
        "busy",
        "legal",
        "supervised",
        "registry",
        "budget",
        "expired",
        "rate",
    ],
)
def test_direct(client, account, monkeypatch, case):
    monkeypatch.setattr("test_applications.setup_candidate", rights)
    headers, job, package, original = ready_package(client, account, monkeypatch, URL)
    enable(monkeypatch, client)
    gates(monkeypatch)
    monkeypatch.setattr(private_browser, "SOCKET", os.environ["FORM_TEST_SOCKET"])
    posts = []
    page = (
        HTML
        if case != "legal"
        else HTML.replace("<button", "<input type=checkbox required><button")
    )

    async def simulate(self, req):
        assert req.headers["host"] == req.extensions["sni_hostname"] == "careers.example.invalid"
        assert (
            req.url.host == "93.184.216.34"
            and req.url.path == "/jobs/finance/apply"
            and "cookie" not in req.headers
        )
        body = page
        if req.method == "POST":
            with engine.connect() as db:
                assert (
                    db.scalar(
                        sa.select(applications.c.state).where(applications.c.id == identifier)
                    )
                    == "submitting"
                )
            assert original in req.content and b"leonie@example.com" in req.content
            posts.append(1)
            body = (
                "ok"
                if case == "uncertain"
                else '<main data-job="finance" data-receipt="test-123456">Application received</main>'
            )
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            stream=httpx.ByteStream(body.encode()),
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", simulate)
    registry = {
        **REGISTRY,
        "destinations": [{**SITE, "sha256": hashlib.sha256(page.encode()).hexdigest()}],
    }
    assert client.put(ROOT + "/platform/applicant", headers=headers, json=registry).is_success
    policy = AgentPolicy(mode="supervised", from_time="00:00", until_time="00:00")
    assert client.put(
        ROOT + "/agent/settings", headers=headers, json=policy.model_dump(mode="json")
    ).is_success
    from test_applications import prepare_application

    from app.agent_service import reserve

    row = prepare_application(client, headers, job, package, URL)
    identifier = UUID(row["id"])
    base = ROOT + "/application-executions/" + str(identifier)
    with engine.begin() as db:
        actor = owner_for(db, identifier)
        owner = actor.candidate_id
        db.execute(agents.update().where(agents.c.candidate_id == owner).values(state="active"))
        reserve(db, owner, UUID(job), "application", row["manifest_key"], application_id=identifier)

    def decision():
        rows = client.get(ROOT + "/agent/action-required").json()
        matches = [i for i in rows if i["id"] == row["id"]]
        assert len(matches) == 1
        return matches[0]

    path = ROOT + "/agent/delegation"
    assert decision()["code"] == "individual_approval"
    assert client.get(base + "/method").json()["method"] == "applicant-supervised"
    settings = {**POLICY, "minimum": 100 if case == "threshold" else 90}
    digest = client.post(path + "/review", headers=headers, json=settings).json()["review"]
    consent = {**settings, "review": digest, "transfer": True, "submit": True}
    assert client.put(path, headers=headers, json={**consent, "transfer": False}).status_code == 409
    redis.delete("jobrovo:direct:get", "jobrovo:direct:post")
    if case == "supervised":
        review = client.post(base + "/applicant/review", headers=headers)
        assert review.is_success, review.text
        redis.delete("jobrovo:direct:get")
        assert (
            client.post(
                base + "/applicant/submit",
                headers=headers,
                json={"review": review.json()["review"], "transfer": True, "submit": True},
            ).status_code
            == 202
        )
    else:
        assert client.put(path, headers=headers, json=consent).is_success
        assert client.put(path, headers=headers, json=consent).status_code == 409
        if case == "budget":
            from app.candidate_schemas import Budget
            from app.platform_services import save_shared

            with engine.begin() as db:
                save_shared(
                    db, "ai-budgets", Budget(global_daily_requests=0).model_dump(mode="json")
                )
        if case == "busy":
            monkeypatch.setattr(private_browser, "call", lambda op: {"active": 1})
        method = client.get(base + "/method").json()["method"]
        assert method == (
            "applicant-supervised" if case in {"threshold", "budget"} else "applicant-autopilot"
        )
        item = decision()
        assert item["method"] == method
        if case in {"busy", "success", "uncertain", "revoke"}:
            assert item["lane"] == "waiting" and item["code"] == "pending_check"
        with engine.begin() as db:
            advance_applications(db, actor, owner, policy, uuid4())
        if case in {"busy", "threshold", "legal", "budget"}:
            assert client.get(base).json()["state"] == "prepared" and not posts
            return
    assert client.get(base).json()["state"] == "queued"
    assert decision()["lane"] == "waiting"
    if case == "revoke":
        assert client.delete(path, headers=headers).is_success
        assert decision()["code"] == "individual_approval"
    if case == "stop":
        assert client.post(ROOT + "/agent/control/emergency-stop", headers=headers).is_success
    if case == "registry":
        assert client.put(
            ROOT + "/platform/applicant", headers=headers, json={**registry, "enabled": False}
        ).is_success
    if case == "rate":
        redis.set("jobrovo:direct:post", "1", ex=90)
    if case == "expired":
        with engine.begin() as db:
            db.execute(
                applications.update()
                .where(applications.c.id == identifier)
                .values(
                    approval={**client.get(base).json()["approval"], "expires_at": "2000-01-01"}
                )
            )
    if case == "changed":
        page += " "
    redis.delete("jobrovo:direct:get")
    execute(str(identifier))
    execute(str(identifier))
    final = client.get(base).json()
    if case == "rate":
        assert not posts and final["state"] == "queued"
    elif case in {"revoke", "stop", "changed", "registry", "expired"}:
        assert not posts and final["state"] in {"blocked", "prepared"}
    else:
        assert posts == [1]
        if case == "uncertain":
            assert decision()["priority"] == "Urgent"
        assert final["state"] == ("submission_uncertain" if case == "uncertain" else "submitted")
        assert client.get(base + "/method").json()["method"] == "blocked"


@pytest.mark.parametrize(
    "case", ["redirect", "cookie", "oversized", "compressed", "timeout", "wrong_job"]
)
def test_transport_restrictions(case, monkeypatch):
    gates(monkeypatch)
    calls = []

    async def simulate(self, req):
        calls.append(req.url)
        headers = {"content-type": "text/html; charset=utf-8"}
        if case == "timeout":
            raise httpx.ReadTimeout("private")
        if case == "cookie":
            headers["set-cookie"] = "private"
        if case == "compressed":
            headers["content-encoding"] = "gzip"
        if case == "redirect":
            headers["location"] = "http://127.0.0.1"
        body = (
            b"x" * 131073
            if case == "oversized"
            else b'<main data-job="other" data-receipt="test-123456">Application received</main>'
        )
        return httpx.Response(
            302 if case == "redirect" else 200, headers=headers, stream=httpx.ByteStream(body)
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", simulate)
    with pytest.raises(HTTPException):
        applicant.request(
            URL, applicant.pin(URL), ({"name": "Example"}, ("cv.pdf", b"%PDF-", "application/pdf"))
        )
    assert len(calls) == 1
