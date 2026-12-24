"""Controlled CV failure and recovery cases. Use disposable PostgreSQL and Redis."""

# ruff: noqa: F811
import json
import logging
from uuid import uuid4

import pytest
from test_easy import ROOT, connect, provider  # noqa: F401
from test_foundation import account, client, login, migrated  # noqa: F401
from test_platform import actors  # noqa: F401

from app.ai_provider import TransportTimeout
from app.candidate_jobs import cv_chunks, process
from app.document_render import TEMPLATES, render_docx
from app.logging_config import JsonLog


def test_chunks_are_bounded_and_cover_the_document():
    text = "Berufserfahrung\n" + "\n".join(f"Position {i} responsibilities" for i in range(999))
    chunks = cv_chunks(text)
    assert len(chunks) > 1 and max(map(len, chunks)) <= 6000
    assert " ".join(" ".join(chunks).split()) == " ".join(text.split())
    assert cv_chunks("Short CV") == ["Short CV"]


def test_redaction():
    sentinel = "sk-private-cv-sentinel"
    record = logging.LogRecord("test", 30, "fake", 1, "error with %s", (sentinel,), None)
    record.model = sentinel
    record.correlation_id = uuid4()
    record.raw_result = {"patient": sentinel}
    formatted = json.loads(JsonLog("worker").format(record))
    assert formatted["event"] == "log.redacted"
    assert formatted["correlation_id"] == str(record.correlation_id)
    assert sentinel not in json.dumps(formatted)


@pytest.mark.parametrize("phase", ["connection", "response", "read"])
def test_provider_timeout_phase(monkeypatch, phase):
    from app.ai_provider import OPENAI_URL, provider_request

    class Connection:
        sock = type("Socket", (), {"settimeout": lambda self, v: None})()
        status = 200

        def __init__(self, _host, timeout):
            assert timeout == 8

        def enter(self, stage):
            if stage == phase:
                raise TimeoutError("private-payload-sentinel")

        def connect(self):
            self.enter("connection")

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            self.enter("response")
            return self

        def read1(self, _n):
            self.enter("read")

        def close(self):
            pass

    monkeypatch.setattr("app.ai_provider.public_addresses", lambda _: ["192.0.2.1"])
    monkeypatch.setattr("app.ai_provider.http.client.HTTPSConnection", Connection)
    with pytest.raises(TransportTimeout) as err:
        provider_request(OPENAI_URL, "sk-test", "/chat/completions", 75, {})
    assert err.value.category == phase + "_timeout"
    assert "sentinel" not in str(err.value)


def test_cv_timeout_resume_and_access(actors, provider, monkeypatch, caplog):
    (admin, _ah), (c, h, _), (other, _, _) = actors
    connect(c, h)
    writes = []
    calls = []
    roles = [
        {
            "company": "Example Systems",
            "title": "Product Manager",
            "start": "2019",
            "end": "2026",
            "responsibilities": "Led partner discovery, prioritized enterprise integrations and owned product rollout.",
        },
        {
            "company": "Example Bank",
            "title": "Project Manager",
            "start": "2010",
            "end": "2019",
            "responsibilities": "Coordinated cross-functional releases and integrated portfolio reporting.",
        },
    ]
    quotes = [f"{r['title']} at {r['company']} {r['start']}–{r['end']}" for r in roles]
    lines = []
    for quote, role in zip(quotes, roles, strict=True):
        lines += [
            ("body", line)
            for line in [
                quote,
                role["responsibilities"],
                *(
                    f"Initiative {i} included delivery planning, status checks and cost tracking."
                    for i in range(90)
                ),
                "",
            ]
        ]
    doc = render_docx(lines, TEMPLATES["classic"], "en")
    path = ROOT + "/profile/cv"
    uploaded = c.post(
        path,
        headers=h,
        files={
            "file": (
                "synthetic-career.docx",
                doc,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert uploaded.is_success, uploaded.text
    cv = uploaded.json()
    endpoint = path + "/" + cv["id"] + "/parse"
    assert c.post(endpoint, headers=h, json={"consent": False}).status_code == 422
    monkeypatch.setattr("app.candidate_jobs.publish", lambda run: writes.append(run) or True)

    def fake(url, key, operation, timeout, payload):
        assert timeout == 75 or 5 <= timeout < 75
        assert operation == "/chat/completions"
        text = json.loads(payload["messages"][1]["content"])["task_input"]
        calls.append(text)
        if len(calls) in {2, 3}:
            raise TransportTimeout("response")
        facts = [
            {"section": "employment", "value": role, "evidence": quote}
            for quote, role in zip(quotes, roles, strict=True)
            if quote in text
        ]
        return {
            "choices": [{"message": {"content": json.dumps({"facts": facts})}}],
            "usage": {"prompt_tokens": 70, "completion_tokens": 40, "total_tokens": 110},
        }

    monkeypatch.setattr("app.candidate_jobs.provider_request", fake)
    first = c.post(endpoint, headers=h, json={"consent": True}).json()["id"]
    assert c.post(endpoint, headers=h, json={"consent": True}).json()["id"] == first
    process.run(first)
    before = c.get(ROOT + "/executions/" + first).json()
    assert before["status"] == "failed" and before["result"]["category"] == "response_timeout", (
        before
    )
    assert before["result"]["completed"] == 1
    assert c.get(ROOT + "/profile/completeness").json()["cv_analysis"]["status"] == "failed"
    assert other.get(ROOT + "/executions/" + first).status_code == 404
    assert other.get(ROOT + "/admin/processing-failures").status_code == 403
    rows = admin.get(
        ROOT + "/admin/processing-failures?operation=cv-parsing&category=response_timeout"
    ).json()
    assert rows[0]["correlation_id"] == before["correlation_id"]
    assert texts_unique(calls[:3]) == 2
    second = c.post(endpoint, headers=h, json={"consent": True}).json()["id"]
    process.run(second)
    process.run(second)
    after = c.get(ROOT + "/executions/" + second).json()
    assert after["status"] == "succeeded" and after["result"]["counts"]["employment"] == 2, after
    assert calls.count(calls[0]) == 1
    assert len(writes) == 2
    records = c.get(ROOT + "/profile/knowledge/employment").json()
    assert len(records) == 2 and all(r["status"] == "pending" for r in records)
    for record in records:
        expected = next(role for role in roles if role["company"] == record["value"]["company"])
        assert all(record["value"][field] == value for field, value in expected.items())
    saved_cv = c.get(path + "/versions").json()[0]
    assert c.get(ROOT + "/files/" + saved_cv["file_id"]).content == doc
    assert any(
        getattr(r, "correlation_id", None) and str(r.correlation_id) == before["correlation_id"]
        for r in caplog.records
    )
    queued = c.post(endpoint, headers=h, json={"consent": True, "force": True}).json()["id"]
    assert c.post(path + "/" + cv["id"] + "/stop", headers=h).json() == {"stopped": True}
    process.run(queued)
    assert c.get(ROOT + "/executions/" + queued).json()["result"]["category"] == "cancelled"

    sentinel = "PRIVATE_RESPONSE_SENTINEL"
    monkeypatch.setattr(
        "app.candidate_jobs.provider_request",
        lambda *args: {"choices": [{"message": {"content": sentinel}}]},
    )
    invalid = c.post(endpoint, headers=h, json={"consent": True, "force": True}).json()["id"]
    process.run(invalid)
    failure = c.get(ROOT + "/executions/" + invalid).json()
    assert failure["result"]["category"] == "structured"
    assert sentinel not in json.dumps(failure)
    assert c.get(ROOT + "/profile/knowledge/employment").json() == records


def texts_unique(calls):
    return len(set(calls))


def test_grouped_decision_backlog(actors, monkeypatch):
    from time import perf_counter

    from test_platform import make_profile

    from app.db import engine
    from app.job_models import vacancies

    _, (c, headers, identity), (other, other_headers, _) = actors
    with engine.begin() as db:
        owner = make_profile(db, identity)
        db.execute(
            vacancies.insert(),
            [
                {
                    "candidate_id": owner,
                    "employer_key": "example",
                    "state": "details_pending",
                    "details": {
                        "title": f"Analyst {i}",
                        "employer": "Example",
                        "location": "Berlin",
                    },
                    "decision": {},
                }
                for i in range(110)
            ],
        )
    started = perf_counter()
    rows = c.get(ROOT + "/agent/action-required").json()
    print("DECISIONS_MS", round((perf_counter() - started) * 1000, 1))
    group = next(i for i in rows if i["code"] == "vacancy_descriptions")
    assert group["affected_count"] == 110 and len(group["affected"]) == 110
    assert len({i["id"] for i in group["affected"]}) == 110
    assert not any(
        i.get("code") == "vacancy_descriptions"
        for i in other.get(ROOT + "/agent/action-required").json()
    )

    assert c.put(
        ROOT + "/discovery/configuration/job-sources",
        headers=headers,
        json={
            "boards": [
                {
                    "adapter": "greenhouse",
                    "account": "example",
                    "employer": "Example",
                    "enabled": True,
                    "authorized": True,
                }
            ]
        },
    ).is_success
    job = next(item for item in group["affected"] if item["title"] == "Analyst 2")
    path = ROOT + "/jobs/retry-incomplete"
    monkeypatch.setattr("app.job_api.publish", lambda _: True)
    scope = {"jobs": [job["id"]]}
    assert other.post(path, headers=other_headers, json=scope).status_code == 409
    response = c.post(path, headers=headers, json=scope)
    assert response.status_code == 202 and response.json()["count"] == 1, response.text
