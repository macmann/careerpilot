"""Application boundaries exercised through real qualification and document preparation."""

# ruff: noqa: F811
from datetime import timedelta
from hashlib import sha256
from os import getenv
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from test_assessment import OPTIONAL, ROOT, SKILL, provider_fixture, run_job, setup_candidate
from test_documents import BLOCKS, prepare
from test_foundation import account, client, login, migrated  # noqa: F401

from app.application_adapters import ADAPTERS, fixture_reference
from app.application_models import applications
from app.application_rules import normalize_destination, provider_for
from app.cv_text import DOCX
from app.db import config, engine, now
from app.document_render import TEMPLATES, render_docx

MANUAL = "https://boards.greenhouse.io/example/jobs/123"
FIXTURE = "https://applications.careerpilot.test/jobs/finance"


def ready_package(
    client,
    account,
    monkeypatch,
    destination=MANUAL,
    *,
    additional_requirements="",
    expected_package_state="ready",
):
    headers, skill, _ = setup_candidate(client, account)
    provider_fixture(monkeypatch, skill, OPTIONAL)
    result = client.post(
        ROOT + "/jobs/import-url",
        headers=headers,
        json={
            "title": "Finance analyst",
            "employer": "Example AG",
            "source_url": "https://www.linkedin.com/jobs/view/15480",
            "application_url": destination,
            "description": f"{SKILL}\n{OPTIONAL}\n{additional_requirements}",
        },
    )
    assert result.is_success, result.text
    job = result.json()["job_id"]
    _, detail = run_job(client, headers, job)
    assert detail["state"] == "qualified", detail
    original = render_docx(BLOCKS, TEMPLATES["classic"], "de")
    upload = client.post(
        ROOT + "/profile/cv", headers=headers, files={"file": ("profile.docx", original, DOCX)}
    )
    assert upload.is_success, upload.text
    profile = client.post(
        ROOT + "/profile/knowledge/personal",
        headers=headers,
        json={
            "value": {"full_name": "Léonie Müller", "email": "leonie@example.com"},
        },
    )
    assert profile.is_success, profile.text
    preferences = client.put(
        ROOT + "/preferences/documents",
        headers=headers,
        json={
            "cv_level": "disabled",
            "formats": ["docx"],
            "require_cv_review": False,
            "attest_original_cv": True,
        },
    )
    assert preferences.is_success, preferences.text
    monkeypatch.setattr("app.document_api.publish", lambda _: True)
    package = prepare(client, headers, job)["items"][0]
    assert package["state"] == expected_package_state, package
    return headers, job, package["package_id"], original


def prepare_application(client, headers, job, package, url=MANUAL, **params):
    response = client.post(
        f"{ROOT}/jobs/{job}/applications/prepare",
        headers=headers,
        json={
            "package_id": package,
            "destination": url,
            **params,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def action(client, headers, entry, name, data=None):
    if data is None and name in {"approve", "submit"}:
        data = {"manifest_key": entry["manifest_key"], "authorize": True}
    return client.post(
        f"{ROOT}/application-executions/{entry['id']}/{name}", headers=headers, json=data
    )


@pytest.mark.parametrize(
    "value",
    [
        "https://127.0.0.1/jobs",
        "https://[::1]/jobs",
        "http://example.org/jobs",
        "https://user@example.com/jobs",
        "https://example.com:444/jobs",
        "https://evil.local/jobs",
        "https://example.com/%0Aentry",
        "https://example.com/%5cjob",
    ],
)
def test_destination_restrictions(value):
    assert normalize_destination(value) is None
    assert provider_for("greenhouse.io.example.com") == "external"


def test_manual_approval_ownership_and_duplicate_prevention(client, account, monkeypatch):
    headers, job, package, _ = ready_package(client, account, monkeypatch)
    options = client.get(f"{ROOT}/application-packages/{package}/destinations").json()
    assert {
        "url": MANUAL,
        "provider": "greenhouse",
        "methods": ["manual"],
        "source": "application_link",
    } in options
    entry = prepare_application(client, headers, job, package)
    assert prepare_application(client, headers, job, package)["id"] == entry["id"]
    assert entry["state"] == "prepared"
    assert action(client, headers, entry, "submit").status_code == 409
    assert action(client, headers, entry, "approve").json()["authorization_current"]
    assert action(client, headers, entry, "submit").json()["state"] == "manual_handoff"
    assert action(client, headers, entry, "submit").status_code == 409
    assert action(client, headers, entry, "cancel").status_code == 409
    confirmed = action(
        client, headers, entry, "resolve", {"submitted": True, "reference": "candidate receipt"}
    )
    assert confirmed.json()["receipt"]["source"] == "candidate_attested"
    assert client.get(f"{ROOT}/jobs/{job}").json()["state"] == "applied"
    assert (
        client.post(
            f"{ROOT}/jobs/{job}/applications/prepare",
            headers=headers,
            json={"package_id": package, "destination": MANUAL},
        ).status_code
        == 409
    )
    path = f"{ROOT}/application-executions/{entry['id']}"
    assert [item["event"] for item in client.get(path + "/events").json()] == [
        "prepared",
        "approved",
        "manual_handoff",
        "submitted",
    ]
    login(client, account()[0])
    assert client.get(path).status_code == 404
    assert client.get(path + "/events").status_code == 404


def test_stale_package_or_expired_approval_blocks_manual_claim(client, account, monkeypatch):
    headers, job, package, _ = ready_package(client, account, monkeypatch)
    entry = prepare_application(client, headers, job, package)
    assert action(client, headers, entry, "approve").is_success
    with engine.begin() as db:
        approval = dict(
            db.scalar(sa.select(applications.c.approval).where(applications.c.id == entry["id"]))
        )
        approval["expires_at"] = (now() - timedelta(seconds=1)).isoformat()
        db.execute(
            applications.update().where(applications.c.id == entry["id"]).values(approval=approval)
        )
    assert action(client, headers, entry, "submit").status_code == 409
    assert action(client, headers, entry, "approve").is_success
    assert client.put(
        ROOT + "/preferences/professional-threshold", headers=headers, json={"minimum": 99}
    ).is_success
    assert action(client, headers, entry, "submit").status_code == 409
    assert client.get(f"{ROOT}/application-executions/{entry['id']}").json()["attempted_at"] is None
    assert action(client, headers, entry, "cancel").is_success


def test_fixture_approval_uses_exact_artifact_and_reconciles_without_resubmitting(
    client, account, monkeypatch
):
    monkeypatch.setattr(config, "application_fixture_enabled", True)
    headers, job, package, original = ready_package(client, account, monkeypatch, FIXTURE)
    entry = prepare_application(client, headers, job, package, FIXTURE, method="fixture_playwright")
    assert entry["manifest"]["destination"]["methods"] == ["fixture_api", "fixture_playwright"]
    assert entry["state"] == "needs_input"
    assert action(client, headers, entry, "approve").status_code == 409
    entry = action(client, headers, entry, "answer", {"answer": False}).json()
    assert entry["manifest"]["screening"]["answer"] == {"value": False, "source": "candidate"}
    assert action(client, headers, entry, "approve").is_success
    revised = action(client, headers, entry, "answer", {"answer": True}).json()
    assert revised["manifest_key"] != entry["manifest_key"]
    assert action(client, headers, entry, "submit").status_code == 409
    assert action(client, headers, revised, "approve").is_success
    confirmation = str(uuid4())
    submitted = []

    class LostResponse:
        def submit(self, run_id, manifest, documents):
            submitted.append(run_id)
            assert manifest["screening"]["answer"]["value"] is True
            assert [(kind, upload[1]) for kind, upload in documents] == [("cv", original)]
            raise httpx.ReadTimeout("Lost response after the fixture accepted the application")

        def lookup(self, run_id, manifest):
            assert submitted == [run_id]
            return confirmation

    monkeypatch.setitem(ADAPTERS, "fixture_playwright", LostResponse())
    from app.application_worker import execute

    monkeypatch.setattr("app.application_worker.publish", lambda _identifier: False)
    assert action(client, headers, revised, "submit").status_code == 202
    assert action(client, headers, revised, "submit").status_code == 202
    assert not submitted
    execute.run(revised["id"])
    execute.run(revised["id"])
    assert len(submitted) == 1
    assert action(client, headers, revised, "submit").status_code == 409
    assert action(client, headers, revised, "resolve", {"submitted": False}).status_code == 409
    result = action(client, headers, revised, "reconcile").json()
    assert result["receipt"]["reference"] == confirmation
    assert result["receipt"]["artifacts"][0]["sha256"] == sha256(original).hexdigest()


def test_unapproved_channel_upgrade_is_blocked(client, account, monkeypatch):
    monkeypatch.setattr(config, "application_fixture_enabled", True)
    headers, job, package, _ = ready_package(client, account, monkeypatch)
    path = f"{ROOT}/jobs/{job}/applications/prepare"
    for destination in [MANUAL, FIXTURE]:
        result = client.post(
            path,
            headers=headers,
            json={
                "package_id": package,
                "method": "fixture_api",
                "destination": destination,
            },
        )
        assert result.status_code == 409


def test_fixture_confirmation_checks_execution_and_hashes():
    run_id = uuid4()
    manifest = {
        "destination": {"url": FIXTURE},
        "documents": {
            "cv": {
                "upload_file_id": "file1",
                "artifacts": [{"file_id": "file1", "filename": "CV.pdf", "sha256": "checksum"}],
            }
        },
    }
    body = {
        "execution_id": str(run_id),
        "vacancy": "finance",
        "confirmation": str(uuid4()),
        "artifact_sha256": ["checksum"],
    }
    assert fixture_reference(body, run_id, manifest) == body["confirmation"]
    with pytest.raises(ValueError, match="does not match"):
        fixture_reference({**body, "artifact_sha256": ["altered"]}, run_id, manifest)


def test_browser_tickets_are_owner_and_session_bound(client, account, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    calls = []

    def fixture(method, path, data=None):
        calls.append((method, path, data))
        return SimpleNamespace(content=b"synthetic-image")

    monkeypatch.setattr("app.browser_api.runtime", fixture)
    headers, job, package, _ = ready_package(client, account, monkeypatch, FIXTURE)
    entry = prepare_application(
        client, headers, job, package, FIXTURE, method="fixture_playwright", answer=True
    )
    created = client.post(
        ROOT + "/browser/sessions", headers=headers, json={"application_id": entry["id"]}
    )
    assert created.status_code == 201, created.text
    path = f"{ROOT}/browser/sessions/{created.json()['id']}"
    assert client.get(path + "/frame").status_code == 403
    ticket = client.post(path + "/access-ticket", headers=headers).json()["ticket"]
    ticket_header = {**headers, "x-browser-ticket": ticket}
    assert client.get(path + "/frame", headers=ticket_header).content == b"synthetic-image"
    assert (
        client.post(path + "/input", headers=ticket_header, json={"key": "Tab"}).status_code == 409
    )
    assert client.post(path + "/takeover", headers=headers).is_success
    assert client.post(path + "/input", headers=ticket_header, json={"key": "Tab"}).is_success
    assert client.post(path + "/pause", headers=headers).is_success
    assert action(client, headers, entry, "approve").is_success
    assert action(client, headers, entry, "submit").status_code == 409
    assert client.post(path + "/stop", headers=headers).is_success
    assert client.post(path + "/restart", headers=headers).is_success
    assert client.get(path + "/frame", headers=ticket_header).status_code == 403
    assert client.post(path + "/stop", headers=headers).is_success
    assert client.delete(path + "/profile", headers=headers).is_success
    assert client.get(path + "/frame", headers=ticket_header).status_code == 409
    login(client, account()[0])
    assert client.get(path + "/frame", headers=ticket_header).status_code == 404
    assert any(runtime_path.endswith("/input") for _, runtime_path, _ in calls)


@pytest.mark.skipif(
    getenv("CAREERPILOT_LIVE_FIXTURE_TEST") != "1",
    reason="Requires the private fixture Compose overlay",
)
@pytest.mark.parametrize("method", ["fixture_api", "fixture_playwright"])
def test_real_private_portal_roundtrip(client, account, monkeypatch, method):
    assert config.application_fixture_enabled
    headers, job, package, original = ready_package(client, account, monkeypatch, FIXTURE)
    entry = prepare_application(client, headers, job, package, FIXTURE, method=method, answer=False)
    if method == "fixture_playwright":
        opened = client.post(
            ROOT + "/browser/sessions", headers=headers, json={"application_id": entry["id"]}
        )
        assert opened.is_success, opened.text
        session = f"{ROOT}/browser/sessions/{opened.json()['id']}"
        ticket = client.post(session + "/access-ticket", headers=headers).json()["ticket"]
        frame = client.get(session + "/frame", headers={"x-browser-ticket": ticket})
        assert frame.content.startswith(b"\x89PNG"), frame.text
        assert client.post(session + "/takeover", headers=headers).is_success
        assert client.post(
            session + "/input", headers={**headers, "x-browser-ticket": ticket}, json={"key": "Tab"}
        ).is_success
        assert client.post(session + "/pause", headers=headers).is_success
        assert client.post(session + "/resume", headers=headers).is_success
        assert client.post(session + "/stop", headers=headers).is_success
        assert client.post(session + "/restart", headers=headers).is_success
        assert (
            client.get(session + "/frame", headers={"x-browser-ticket": ticket}).status_code == 403
        )
        assert client.post(session + "/stop", headers=headers).is_success
        assert client.delete(session + "/profile", headers=headers).is_success
    assert action(client, headers, entry, "approve").is_success
    from app.application_worker import execute

    monkeypatch.setattr("app.application_worker.publish", lambda _identifier: False)
    queued = action(client, headers, entry, "submit")
    assert queued.status_code == 202, queued.text
    execute.run(entry["id"])
    result = client.get(f"{ROOT}/application-executions/{entry['id']}")
    assert result.is_success, result.text
    assert result.json()["state"] == "submitted", result.text
    assert result.json()["receipt"]["source"] == method
    assert result.json()["receipt"]["artifacts"][0]["sha256"] == sha256(original).hexdigest()
    assert action(client, headers, entry, "submit").status_code == 409


def test_queue_recovery_rechecks_approval_and_never_republishes_uncertain(
    client, account, monkeypatch
):
    from app.application_worker import execute, outbox

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    monkeypatch.setattr("app.application_worker.publish", lambda _identifier: False)
    headers, job, package, _ = ready_package(client, account, monkeypatch, FIXTURE)
    entry = prepare_application(
        client, headers, job, package, FIXTURE, method="fixture_api", answer=True
    )
    assert action(client, headers, entry, "approve").is_success
    assert action(client, headers, entry, "submit").status_code == 202
    published = []
    monkeypatch.setattr("app.application_worker.publish", published.append)
    outbox()
    assert str(entry["id"]) in list(map(str, published))
    identifier = UUID(entry["id"])
    with engine.begin() as db:
        approval = db.scalar(
            sa.select(applications.c.approval).where(applications.c.id == identifier)
        )
        approval["expires_at"] = (now() - timedelta(seconds=1)).isoformat()
        db.execute(
            applications.update().where(applications.c.id == identifier).values(approval=approval)
        )
    execute.run(entry["id"])
    path = f"{ROOT}/application-executions/{identifier}"
    assert client.get(path).json()["state"] == "blocked"
    assert client.get(path).json()["attempted_at"] is None
    with engine.begin() as db:
        db.execute(
            applications.update()
            .where(applications.c.id == identifier)
            .values(
                state="submitting",
                attempted_at=now() - timedelta(minutes=5),
            )
        )
    published.clear()
    outbox()
    assert identifier not in published
    execute.run(entry["id"])
    assert client.get(path).json()["state"] == "submission_uncertain"


def test_real_celery_delivery_completes_after_http_returns(client, account, monkeypatch):
    from threading import Event
    from time import monotonic, sleep

    from celery.contrib.testing.worker import start_worker

    from app.application_worker import execute
    from app.operations import app

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    headers, job, package, _ = ready_package(client, account, monkeypatch, FIXTURE)
    entry = prepare_application(
        client, headers, job, package, FIXTURE, method="fixture_api", answer=True
    )
    assert action(client, headers, entry, "approve").is_success
    allow_receipt = Event()
    calls = []

    class WaitingPortal:
        def submit(self, run_id, manifest, documents):
            calls.append(run_id)
            if not allow_receipt.wait(8):
                raise AssertionError("The HTTP request did not return independently of the worker")
            return str(uuid4())

    monkeypatch.setitem(ADAPTERS, "fixture_api", WaitingPortal())
    test_queue = f"application-test-{uuid4()}"
    send = execute.apply_async

    def send_to_test_queue(*args, **kwargs):
        return send(*args, **{**kwargs, "queue": test_queue})

    monkeypatch.setattr(execute, "apply_async", send_to_test_queue)
    with start_worker(app, queues=[test_queue], perform_ping_check=False, shutdown_timeout=15):
        try:
            queued = action(client, headers, entry, "submit")
            assert queued.status_code == 202, queued.text
            assert queued.json()["state"] == "queued"
        finally:
            allow_receipt.set()
        deadline = monotonic() + 8
        path = f"{ROOT}/application-executions/{entry['id']}"
        while monotonic() < deadline:
            result = client.get(path).json()
            if result["state"] == "submitted":
                break
            sleep(0.1)
        assert result["state"] == "submitted", result
        assert calls == [UUID(entry["id"])]


@pytest.mark.skipif(
    getenv("CAREERPILOT_ADAPTIVE_FIXTURE") is None,
    reason="Requires the real adaptive fixture service",
)
@pytest.mark.parametrize("vacancy, expected", [("contact", "submitted"), ("multistep", "blocked")])
def test_adaptive_browser_use_roundtrip(client, account, monkeypatch, vacancy, expected):
    from time import monotonic, sleep

    from pydantic import SecretStr

    from app.application_worker import execute

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    monkeypatch.setattr(
        config,
        "app_secret_key",
        SecretStr(getenv("CAREERPILOT_ADAPTIVE_SECRET", "careerpilot-controlled-test")),
    )
    monkeypatch.setattr(
        "app.application_adapters.FIXTURE_ENDPOINT", getenv("CAREERPILOT_ADAPTIVE_FIXTURE")
    )
    use_queue = getenv("CAREERPILOT_ADAPTIVE_USE_QUEUE") == "1"
    if not use_queue:
        monkeypatch.setattr("app.application_worker.publish", lambda _identifier: False)
    destination = f"https://applications.careerpilot.test/jobs/{vacancy}"
    headers, job, package, original = ready_package(client, account, monkeypatch, destination)
    entry = prepare_application(
        client, headers, job, package, destination, method="fixture_adaptive", answer=True
    )
    assert action(client, headers, entry, "submit").status_code == 409
    assert action(client, headers, entry, "approve").is_success
    assert action(client, headers, entry, "submit").status_code == 202
    if not use_queue:
        execute.run(entry["id"])
    path = f"{ROOT}/application-executions/{entry['id']}"
    result = client.get(path).json()
    deadline = monotonic() + 55
    while (
        use_queue
        and result["state"] in {"queued", "preparing", "submitting"}
        and monotonic() < deadline
    ):
        sleep(0.25)
        result = client.get(path).json()
    assert result["state"] == expected, result
    events = client.get(path + "/events").json()
    if expected == "submitted":
        assert result["receipt"]["artifacts"][0]["sha256"] == sha256(original).hexdigest()
        assert any(
            item["event"] == "preparing" and item["details"].get("steps") == 1 for item in events
        )
    else:
        assert result["attempted_at"] is None
        assert events[-1]["details"]["steps"] == 2


def test_adaptive_model_rejects_request_without_ticket(client, monkeypatch):
    monkeypatch.setattr(config, "application_fixture_enabled", True)
    response = client.post(
        ROOT + "/internal/adaptive-model",
        json={
            "observation": "synthetic field labels",
            "action_schema": "{}",
        },
    )
    assert response.status_code == 403


def test_adaptive_browser_budget_requires_pricing_before_spend(monkeypatch):
    from app.adaptive_model import enforce_browser_budget
    from app.candidate_jobs import BudgetError

    settings = {
        "adaptive-browser": {"max_workflow_usd": 0.01, "max_daily_usd": 0.02},
        "ai-budgets": {"pricing": {}},
    }
    monkeypatch.setattr(
        "app.adaptive_model.configuration", lambda _db, _owner, name: settings[name]
    )
    with pytest.raises(BudgetError, match="Configure pricing"):
        enforce_browser_budget(
            None,
            uuid4(),
            uuid4(),
            {
                "model": "unpriced",
                "fallback": None,
                "max_output_tokens": 64,
            },
            [],
        )


def test_adaptive_cancellation_prevents_submission(client, account, monkeypatch):
    from app.application_worker import execute

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    monkeypatch.setattr("app.application_worker.publish", lambda _identifier: False)
    headers, job, package, _ = ready_package(client, account, monkeypatch, FIXTURE)
    entry = prepare_application(
        client, headers, job, package, FIXTURE, method="fixture_adaptive", answer=True
    )
    assert action(client, headers, entry, "approve").is_success
    assert action(client, headers, entry, "submit").status_code == 202

    def cancel_during_browser(*_args):
        assert action(client, headers, entry, "cancel").is_success
        return {"state": "prepared", "steps": 1}

    monkeypatch.setattr("app.application_worker.prepare_adaptive", cancel_during_browser)
    execute.run(entry["id"])
    row = client.get(f"{ROOT}/application-executions/{entry['id']}").json()
    assert row["state"] == "cancelled"
    assert row["attempted_at"] is None


def test_configured_adaptive_model_reuses_vault_and_records_usage(client, account, monkeypatch):
    from app.adaptive_model import model_access
    from app.application_worker import owner_for
    from app.models import ai_usage

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    headers, job, package, _ = ready_package(client, account, monkeypatch, FIXTURE)
    entry = prepare_application(
        client, headers, job, package, FIXTURE, method="fixture_adaptive", answer=True
    )
    identifier = UUID(entry["id"])
    assert client.put(
        ROOT + "/preferences/adaptive-browser",
        headers=headers,
        json={
            "model_mode": "configured",
            "max_steps": 1,
        },
    ).is_success
    assert client.put(
        ROOT + "/preferences/ai-routing",
        headers=headers,
        json={
            "routes": {"browser": {"primary": "adaptive-fixture-model"}},
        },
    ).is_success
    with engine.begin() as db:
        db.execute(
            applications.update().where(applications.c.id == identifier).values(state="preparing")
        )
        actor = owner_for(db, identifier)

    def fake_provider(_url, key, path, _timeout, data):
        assert key == "fixture-key"
        assert path == "/chat/completions"
        assert data["model"] == "adaptive-fixture-model"
        return {
            "choices": [{"message": {"content": '{"action":[]}'}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 3, "total_tokens": 12},
        }

    monkeypatch.setattr("app.candidate_jobs.provider_request", fake_provider)
    with model_access(actor, identifier) as controls:
        ticket = {"Authorization": f"Bearer {controls['model_ticket']}"}
        payload = {"observation": "Synthetic form fields", "action_schema": "{}"}
        response = client.post(ROOT + "/internal/adaptive-model", headers=ticket, json=payload)
        assert response.json() == {"action": []}, response.text
        assert (
            client.post(ROOT + "/internal/adaptive-model", headers=ticket, json=payload).status_code
            == 429
        )
        controls["outcome"] = "prepared"
    assert (
        client.post(ROOT + "/internal/adaptive-model", headers=ticket, json=payload).status_code
        == 403
    )
    with engine.connect() as db:
        calls = db.execute(
            sa.select(ai_usage).where(ai_usage.c.candidate_id == actor.candidate_id)
        ).mappings()
        assert any(
            row.task == "browser"
            and row.model == "adaptive-fixture-model"
            and row.usage["total_tokens"] == 12
            for row in calls
        )


def test_stream_ticket_is_owner_bound_mode_bound_and_single_use(client, account, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    from app.browser_api import authorize_stream

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    monkeypatch.setattr("app.browser_api.runtime", lambda *_args, **_kwargs: None)
    headers, job, package, _ = ready_package(client, account, monkeypatch, FIXTURE)
    entry = prepare_application(
        client, headers, job, package, FIXTURE, method="fixture_playwright", answer=True
    )
    opened = client.post(
        ROOT + "/browser/sessions", headers=headers, json={"application_id": entry["id"]}
    )
    assert opened.status_code == 201, opened.text
    identifier = UUID(opened.json()["id"])
    path = f"{ROOT}/browser/sessions/{identifier}"
    assert (
        client.post(path + "/stream-ticket", headers=headers, json={"mode": "control"}).status_code
        == 409
    )
    ticket = client.post(path + "/stream-ticket", headers=headers, json={"mode": "observe"}).json()[
        "ticket"
    ]
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(
            path + "/stream/observe",
            headers={"Origin": "https://example.invalid"},
            subprotocols=["binary", f"cp-ticket.{ticket}"],
        ),
    ):
        pytest.fail("A foreign origin was allowed")
    cookie = client.cookies.get("cp_session")
    assert authorize_stream(cookie, identifier, "observe", ticket)
    from fastapi import HTTPException

    with pytest.raises(HTTPException, match="already used"):
        authorize_stream(cookie, identifier, "observe", ticket)
    ticket = client.post(path + "/stream-ticket", headers=headers, json={"mode": "observe"}).json()[
        "ticket"
    ]
    assert client.post(path + "/takeover", headers=headers).is_success
    assert client.post(path + "/resume", headers=headers).is_success
    with pytest.raises(HTTPException, match="already used"):
        authorize_stream(cookie, identifier, "observe", ticket)


def test_fixture_authentication_pauses_without_transmitting(client, account, monkeypatch):
    from types import SimpleNamespace

    from app.application_worker import execute

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    monkeypatch.setattr("app.application_worker.publish", lambda _identifier: False)
    monkeypatch.setattr(
        "app.browser_api.runtime",
        lambda *_args, **_kwargs: SimpleNamespace(json=lambda: {"authenticated": True}),
    )
    url = "https://applications.careerpilot.test/jobs/auth-finance"
    headers, job, package, _ = ready_package(client, account, monkeypatch, url)
    entry = prepare_application(
        client, headers, job, package, url, method="fixture_playwright", answer=True
    )
    path = f"{ROOT}/application-executions/{entry['id']}"
    assert action(client, headers, entry, "approve").is_success
    assert action(client, headers, entry, "submit").status_code == 202
    execute.run(entry["id"])
    blocked = client.get(path).json()
    assert blocked["state"] == "auth_required"
    assert blocked["attempted_at"] is None
    opened = client.post(
        ROOT + "/browser/sessions", headers=headers, json={"application_id": entry["id"]}
    )
    assert opened.is_success, opened.text
    session = f"{ROOT}/browser/sessions/{opened.json()['id']}"
    assert client.post(session + "/resume", headers=headers).is_success
    assert client.get(path).json()["state"] == "prepared"
    assert action(client, headers, entry, "submit").status_code == 409
    assert client.post(session + "/stop", headers=headers).is_success
    assert action(client, headers, entry, "approve").is_success
    assert action(client, headers, entry, "submit").status_code == 202

    class VerifiedPortal:
        def submit(self, run_id, manifest, documents):
            assert manifest["_fixture_profile"] == opened.json()["id"]
            return str(uuid4())

    monkeypatch.setitem(ADAPTERS, "fixture_playwright", VerifiedPortal())
    execute.run(entry["id"])
    assert client.get(path).json()["state"] == "submitted"


def rfb_handshake(socket):
    pending = bytearray()

    def read(length):
        while len(pending) < length:
            pending.extend(socket.recv(timeout=8))
        data = bytes(pending[:length])
        del pending[:length]
        return data

    assert read(12) == b"RFB 003.008\n"
    socket.send(b"RFB 003.008\n")
    assert 1 in read(read(1)[0])
    socket.send(b"\x01")
    assert read(4) == bytes(4)
    socket.send(b"\x01")
    initial = read(24)
    assert int.from_bytes(initial[:2]) == 1280
    assert int.from_bytes(initial[2:4]) == 800
    read(int.from_bytes(initial[20:24]))


@pytest.mark.skipif(
    getenv("CAREERPILOT_GRAPHICAL_FIXTURE") is None, reason="Requires the Docker graphical fixture"
)
@pytest.mark.parametrize("preparation_only", [False, True])
def test_graphical_fixture_signin_survives_restart(client, account, monkeypatch, preparation_only):
    from struct import pack
    from time import sleep

    from websockets.sync.client import connect

    from app.application_worker import execute

    monkeypatch.setattr("app.application_worker.publish", lambda _identifier: False)
    url = "https://applications.careerpilot.test/jobs/auth-graphical"
    headers, job, package, original = ready_package(client, account, monkeypatch, url)
    entry = prepare_application(
        client, headers, job, package, url, method="fixture_playwright", answer=True
    )
    application = f"{ROOT}/application-executions/{entry['id']}"
    if preparation_only:
        assert client.post(application + "/prepare-browser", headers=headers).status_code == 202
    else:
        assert action(client, headers, entry, "approve").is_success
        assert action(client, headers, entry, "submit").status_code == 202
    execute.run(entry["id"])
    assert client.get(application).json()["state"] == "auth_required"
    response = client.post(
        ROOT + "/browser/sessions", headers=headers, json={"application_id": entry["id"]}
    )
    assert response.is_success, response.text
    session = f"{ROOT}/browser/sessions/{response.json()['id']}"

    def send_password(mode):
        response = client.post(session + "/stream-ticket", headers=headers, json={"mode": mode})
        assert response.is_success, response.text
        with connect(
            f"{getenv('CAREERPILOT_GRAPHICAL_FIXTURE')}{session}/stream/{mode}",
            proxy=None,
            origin=config.app_base_url,
            subprotocols=["binary", f"cp-ticket.{response.json()['ticket']}"],
            additional_headers={"Cookie": f"cp_session={client.cookies.get('cp_session')}"},
        ) as wire:
            rfb_handshake(wire)
            wire.send(pack("!BBHH", 5, 1, 180, 225) + pack("!BBHH", 5, 0, 180, 225))
            sleep(0.25)
            for key in [*map(ord, "fixture-demo"), 0xFF0D]:
                wire.send(pack("!BBHI", 4, 1, 0, key))
                sleep(0.03)
                wire.send(pack("!BBHI", 4, 0, 0, key))
            sleep(1)
            assert client.post(session + "/resume", headers=headers).is_success

    send_password("observe")
    assert client.get(application).json()["state"] == "auth_required"
    assert client.post(session + "/takeover", headers=headers).is_success
    send_password("control")
    if preparation_only:
        assert client.get(application).json()["state"] == "queued"
        execute.run(entry["id"])
    else:
        assert client.post(session + "/stop", headers=headers).is_success
        assert client.post(session + "/restart", headers=headers).is_success
        assert client.post(session + "/stop", headers=headers).is_success
    assert client.get(application).json()["state"] == "prepared"
    assert action(client, headers, entry, "approve").is_success
    assert action(client, headers, entry, "submit").status_code == 202
    execute.run(entry["id"])
    outcome = client.get(application).json()
    assert outcome["state"] == "submitted", outcome
    assert outcome["receipt"]["artifacts"][0]["sha256"] == sha256(original).hexdigest()


@pytest.mark.skipif(
    getenv("CAREERPILOT_GRAPHICAL_FIXTURE") is None, reason="Requires the Docker graphical fixture"
)
@pytest.mark.parametrize("method", ["fixture_playwright", "fixture_adaptive"])
def test_active_browser_takeover_returns_to_same_execution(client, account, monkeypatch, method):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic, sleep

    from websockets.exceptions import InvalidStatus
    from websockets.sync.client import connect

    from app.application_worker import execute

    monkeypatch.setattr("app.application_worker.publish", lambda _identifier: False)
    url = f"https://applications.careerpilot.test/jobs/slow-{method}"
    headers, job, package, original = ready_package(client, account, monkeypatch, url)
    entry = prepare_application(client, headers, job, package, url, method=method, answer=True)
    identifier = entry["id"]
    path = f"{ROOT}/application-executions/{identifier}"
    assert client.post(path + "/prepare-browser", headers=headers).status_code == 202

    def wait_for_session():
        deadline = monotonic() + 10
        while monotonic() < deadline:
            for item in client.get(ROOT + "/browser/sessions").json():
                if item["application_id"] == identifier and item["state"] == "running":
                    return f"{ROOT}/browser/sessions/{item['id']}"
            sleep(0.1)
        pytest.fail("The active execution did not publish its browser session")

    def connect_mode(session, mode):
        deadline = monotonic() + 8
        while monotonic() < deadline:
            ticket = client.post(session + "/stream-ticket", headers=headers, json={"mode": mode})
            assert ticket.is_success, ticket.text
            try:
                return connect(
                    f"{getenv('CAREERPILOT_GRAPHICAL_FIXTURE')}{session}/stream/{mode}",
                    proxy=None,
                    origin=config.app_base_url,
                    subprotocols=["binary", f"cp-ticket.{ticket.json()['ticket']}"],
                    additional_headers={"Cookie": f"cp_session={client.cookies.get('cp_session')}"},
                    close_timeout=1,
                )
            except InvalidStatus:
                sleep(0.15)
        pytest.fail("The active graphical browser did not accept the stream")

    with ThreadPoolExecutor(max_workers=1) as queue:
        work = queue.submit(execute.run, identifier)
        session = wait_for_session()
        with connect_mode(session, "observe") as observer:
            rfb_handshake(observer)
            if method == "fixture_adaptive":
                sleep(1)
            takeover = client.post(session + "/takeover", headers=headers)
            assert takeover.json()["state"] == "pause_requested", takeover.text
        work.result(timeout=45)

    assert client.get(path).json()["state"] == "paused"
    assert (
        client.post(
            session + "/stream-ticket", headers=headers, json={"mode": "observe"}
        ).status_code
        == 409
    )
    with connect_mode(session, "control") as controller:
        rfb_handshake(controller)
        assert client.post(session + "/resume", headers=headers).json()["state"] == "stopped"
    assert client.get(path).json()["state"] == "queued"
    assert action(client, headers, entry, "submit").status_code == 409
    execute.run(identifier)
    outcome = client.get(path).json()
    assert outcome["state"] == "prepared", outcome
    assert outcome["browser_prepared_key"] == entry["manifest_key"]
    assert action(client, headers, entry, "approve").is_success
    assert action(client, headers, entry, "submit").status_code == 202
    execute.run(identifier)
    outcome = client.get(path).json()
    assert outcome["state"] == "submitted", outcome
    assert outcome["receipt"]["artifacts"][0]["sha256"] == sha256(original).hexdigest()
