"""Private preparation tests with real qualification and application manifests."""

# ruff: noqa: F811
import os
from uuid import uuid4

import pytest
from test_applications import MANUAL, action, prepare_application, ready_package
from test_foundation import account, client, login, migrated  # noqa: F401

from app import private_browser as browser
from app.db import config
from app.form_contract import ORIGIN, REGISTRY, capabilities
from app.form_resolution import resolve

ROOT = "/api/v1"


def enable(monkeypatch, client):
    monkeypatch.setattr(config, "application_fixture_enabled", False)
    for k, v in {
        "ENABLED": "true",
        "DESTINATION": "display-check",
        "FORMS": "true",
        "USERS": client.get(ROOT + "/auth/me").json()["id"],
    }.items():
        monkeypatch.setenv("PRIVATE_BROWSER_" + k, v)


def test_real_manual_only(client, account, monkeypatch):
    headers, job, package, _ = ready_package(client, account, monkeypatch)
    row = prepare_application(client, headers, job, package)
    enable(monkeypatch, client)
    path = ROOT + "/application-executions/" + row["id"] + "/form"
    assert client.get(path).json()["state"] == "manual"
    assert client.post(path, headers=headers, json={"action": "open"}).status_code == 403
    for url in (
        MANUAL,
        ORIGIN + "/apply/english?url=x",
        "https://127.0.0.1",
        "https://jobs.lever.co/abc",
        "https://example.jobs.personio.de/abc",
    ):
        assert not capabilities(url).local_fill
    assert not any(c.submit or c.authenticate or c.remote_draft for c in REGISTRY.values())


def test_scoped_evidence():
    fact = {
        "section": "screening-answers",
        "id": "a",
        "value": {
            "category": "screening",
            "contexts": [MANUAL],
            "answer": "Test",
            "answer_type": "text",
        },
    }
    assert resolve("screening", [fact], MANUAL) == ("Test", ["a"])
    assert resolve("screening", [fact], ORIGIN) == (None, [])
    assert resolve("screening", [fact, fact], MANUAL) == (None, [])
    assert resolve(
        "authorization", [{"section": "personal", "value": {"country": "Germany"}}], MANUAL
    ) == (None, [])


def test_checkpoint(client, account, monkeypatch):
    url = ORIGIN + "/apply/english"
    headers, job, package, _ = ready_package(client, account, monkeypatch, url)
    row = prepare_application(client, headers, job, package, url)
    path = ROOT + "/application-executions/" + row["id"] + "/form"
    assert action(client, headers, row, "approve").status_code == 409
    assert client.post(path, headers=headers, json={"action": "open"}).status_code == 403
    enable(monkeypatch, client)
    assert client.post(path, headers=headers, json={"action": "submit"}).status_code == 422
    assert (
        client.post(path, headers=headers, json={"action": "open", "url": MANUAL}).status_code
        == 422
    )
    assert client.post(path, json={"action": "open"}).status_code == 403
    monkeypatch.setattr(
        browser,
        "call",
        lambda *a, **kw: {
            "state": "inspected",
            "step": 1,
            "steps": 1,
            "revision": "x",
            "fields": [
                {
                    "id": "0",
                    "label": "Full name",
                    "type": "text",
                    "required": True,
                    "options": [],
                    "disabled": False,
                    "constraints": {},
                }
            ],
        },
    )
    item = client.post(path, headers=headers, json={"action": "open"}).json()
    assert item["fields"][0]["proposed"] == "Léonie Müller"
    assert (
        client.post(
            path, headers=headers, json={"action": "complete", "revision": str(uuid4())}
        ).status_code
        == 409
    )
    assert client.post(
        ROOT + "/profile/knowledge/skills", headers=headers, json={"value": {"name": "Excel"}}
    ).is_success
    assert client.get(path).json()["state"] == "stale"
    assert (
        client.post(
            path, headers=headers, json={"action": "complete", "revision": item["revision"]}
        ).status_code
        == 409
    )
    others = login(client, account()[0])
    assert client.get(path).status_code == 404
    assert client.post(path, headers=others, json={"action": "open"}).status_code == 404


@pytest.mark.skipif(not os.getenv("FORM_TEST_SOCKET"), reason="Requires isolated Chromium service")
@pytest.mark.parametrize(
    "scenario",
    [
        "english",
        "german",
        "bilingual",
        "upload",
        "salary",
        "authorization",
        "screening",
        "login",
        "captcha",
        "certificate",
        "unsupported",
        "misleading",
        "autosave",
    ],
)
def test_real_form(client, account, monkeypatch, scenario):
    url = ORIGIN + "/apply/" + scenario
    headers, job, package, _ = ready_package(client, account, monkeypatch, url)
    row = prepare_application(client, headers, job, package, url)
    enable(monkeypatch, client)
    monkeypatch.setattr(browser, "SOCKET", os.environ["FORM_TEST_SOCKET"])
    path = ROOT + "/application-executions/" + row["id"] + "/form"

    def post(**body):
        response = client.post(path, headers=headers, json=body)
        assert response.is_success, response.text
        return response.json()

    state = post(action="open")
    try:
        assert state["state"] not in {"interrupted", "busy"}, state
        if scenario in {"login", "captcha"}:
            assert state["state"] == "auth_required"
            return
        if scenario in {"unsupported", "certificate"}:
            assert state["state"] == "waiting"
            return
        for _ in range(2):
            answers = {}
            if scenario in {"salary", "authorization", "screening"}:
                assert state["state"] == "waiting"
                items = client.get(ROOT + "/agent/action-required").json()
                assert len([i for i in items if i["id"] == row["id"]]) == 1
                answers = {
                    state["fields"][0]["id"]: {
                        "salary": "75000",
                        "authorization": "No",
                        "screening": "Specific role",
                    }[scenario]
                }
            state = post(action="complete", revision=state["revision"], answers=answers)
            if state["state"] != "inspected":
                break
        if scenario in {"misleading", "autosave"}:
            assert state["state"] == "blocked"
            return
        assert state["state"] == "review_ready", state
        assert client.get(path).json()["review_key"] == state["review_key"]
        if scenario == "upload":
            assert state["completed"][0]["status"] == "synthetic_upload_confirmed"
        assert client.get(path[:-5]).json()["state"] == "prepared"
        assert action(client, headers, row, "submit").status_code == 409
    finally:
        client.delete(ROOT + "/private-browser/sessions/" + state["session"], headers=headers)


def test_model_gate_and_document_change(client, account, monkeypatch):
    from test_documents import BLOCKS

    from app.candidate_jobs import BudgetError
    from app.cv_text import DOCX
    from app.document_render import TEMPLATES, render_docx

    url = ORIGIN + "/apply/ambiguous"
    headers, job, package, _ = ready_package(client, account, monkeypatch, url)
    row = prepare_application(client, headers, job, package, url)
    enable(monkeypatch, client)
    assert client.put(
        ROOT + "/preferences/adaptive-browser", headers=headers, json={"model_mode": "configured"}
    ).is_success
    path = ROOT + "/application-executions/" + row["id"] + "/form"
    calls = []

    def fixture(op, *args, **kwargs):
        if op == "status":
            return {"state": "closed"}
        return {
            "state": "inspected",
            "step": 1,
            "steps": 1,
            "revision": "fixture",
            "fields": [
                {
                    "id": "0",
                    "label": "Contact mailbox",
                    "type": "email",
                    "options": [],
                    "constraints": {},
                    "disabled": False,
                    "required": True,
                }
            ],
        }

    monkeypatch.setattr(browser, "call", fixture)

    def model(_url, _key, _path, _timeout, payload):
        calls.append(payload)
        assert payload["messages"][-1]["content"] == "Contact mailbox"
        assert "leonie" not in str(payload)
        return {
            "choices": [
                {
                    "message": {
                        "content": '{"purpose":"email","action":"submit"}'
                        if len(calls) == 1
                        else '{"purpose":"email"}'
                    }
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16},
        }

    monkeypatch.setattr("app.candidate_jobs.provider_request", model)

    def inspect(previous=None):
        response = client.post(
            path,
            headers=headers,
            json={
                "action": "open",
                "consent": bool(previous),
                "revision": previous["revision"] if previous else None,
            },
        )
        assert response.is_success, response.text
        return response.json()

    state = inspect()
    assert state["state"] == "waiting" and not calls
    state = inspect(state)
    assert state["state"] == "waiting" and len(calls) == 1
    state = inspect(state)
    assert state["fields"][0]["proposed"] == "leonie@example.com" and state["ai"]["calls"] == 1

    def exhausted(*args):
        raise BudgetError("over limit")

    monkeypatch.setattr("app.form_resolution.enforce_browser_budget", exhausted)
    state = inspect(state)
    assert state["state"] == "waiting" and len(calls) == 2
    new_cv = render_docx(BLOCKS, TEMPLATES["classic"], "en")
    replacement = client.post(
        ROOT + "/profile/cv", headers=headers, files={"file": ("new.docx", new_cv, DOCX)}
    ).json()
    assert not replacement["active"]
    assert client.get(path).json()["state"] == "interrupted"
    assert client.post(
        ROOT + "/profile/cv/" + replacement["id"] + "/activate", headers=headers
    ).is_success
    assert client.get(path).json()["state"] == "stale"


def test_never_infer_salary_period_or_ignore_conflicting_authorization():
    value = {
        "category": "salary-eur-gross-year",
        "answer_type": "currency",
        "contexts": [MANUAL],
        "answer": 65000.0,
    }
    source = [{"section": "screening-answers", "id": "confirmed", "value": value}]
    assert resolve("salary", source, MANUAL) == ("65000", ["confirmed"])
    assert resolve("salary", source, ORIGIN) == (None, [])
    value["category"] = "salary"
    assert resolve("salary", source, MANUAL) == (None, [])
    source = [
        {
            "section": "work-authorization",
            "id": "confirmed",
            "value": {"country": "DE", "status": "authorized"},
        }
    ]
    assert resolve("authorization", source, MANUAL) == ("Yes", ["confirmed"])
    source.append(
        {
            "section": "work-authorization",
            "id": "later",
            "value": {"country": "Germany", "status": "restricted"},
        }
    )
    assert resolve("authorization", source, MANUAL) == (None, [])


@pytest.mark.skipif(not os.getenv("FORM_TEST_SOCKET"), reason="Requires isolated Chromium service")
def test_approved_support(client, account, monkeypatch):
    from test_library import upload

    url = ORIGIN + "/apply/certificate"
    headers, job, package, _ = ready_package(client, account, monkeypatch, url)
    doc = upload(client, headers)["id"]
    path = ROOT + "/application-packages/" + package + "/supporting"
    selection = client.put(
        path, headers=headers, json={"document_ids": [doc], "destination": url}
    ).json()
    assert client.post(
        path + "/approve", headers=headers, json={"manifest_key": selection["manifest_key"]}
    ).is_success
    row = prepare_application(client, headers, job, package, url)
    enable(monkeypatch, client)
    monkeypatch.setattr(browser, "SOCKET", os.environ["FORM_TEST_SOCKET"])
    path = ROOT + "/application-executions/" + row["id"] + "/form"
    first = client.post(path, headers=headers, json={"action": "open"}).json()
    try:
        assert first["state"] == "inspected", first
        assert first["fields"][1]["document"]["id"] == doc
        ready = client.post(
            path, headers=headers, json={"action": "complete", "revision": first["revision"]}
        ).json()
        assert ready["state"] == "review_ready", ready
        assert [x["status"] for x in ready["completed"]] == ["attached", "attached"]
        assert client.put(
            ROOT + "/profile/documents/" + doc,
            headers=headers,
            json={"category": "certification", "title": "Edited"},
        ).is_success
        assert client.get(path).json()["state"] == "stale"
    finally:
        client.delete(ROOT + "/private-browser/sessions/" + first["session"], headers=headers)
