"""Controlled activation through fixture submission and scheduler policy checks."""

# ruff: noqa: F811
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from os import getenv
from uuid import UUID

import pytest
import sqlalchemy as sa
from test_assessment import GERMAN, OPTIONAL, ROOT, SKILL, provider_fixture, setup_candidate
from test_documents import BLOCKS
from test_foundation import account, client, login, migrated  # noqa: F401

from app import application_worker, assessment_worker, discovery, document_worker, operations
from app.agent_policy import AgentPolicy, in_window
from app.cv_text import DOCX
from app.db import config, engine, now
from app.document_render import TEMPLATES, render_docx
from app.job_schemas import Posting
from app.models import runs


def test_overnight_window_uses_the_start_day():
    policy = AgentPolicy(weekdays={5}, from_time="22:00", until_time="05:00")
    assert in_window(policy, datetime(2026, 10, 25, 2, tzinfo=UTC))
    assert not in_window(policy, datetime(2026, 10, 25, 4, tzinfo=UTC))


def settings(client, headers, path, body):
    response = client.put(ROOT + path, json=body, headers=headers)
    assert response.is_success, response.text


@pytest.mark.skipif(
    getenv("CAREERPILOT_LIVE_FIXTURE_TEST") != "1", reason="Requires the private fixture"
)
@pytest.mark.parametrize(
    ("mode", "language_gate", "budget_limited", "expected"),
    [
        ("authorized", False, False, "submitted"),
        ("supervised", False, False, "prepared"),
        ("discovery", False, False, None),
        ("assessment", False, False, None),
        ("preparation", False, False, None),
        ("authorized", True, False, None),
        ("authorized", False, True, None),
    ],
)
def test_agent_activation_advances_to_one_confirmed_fixture_application(
    client, account, monkeypatch, mode, language_gate, budget_limited, expected
):
    monkeypatch.setattr(config, "scheduler_enabled", True)
    headers, skill, _ = setup_candidate(client, account)
    if mode == "authorized":
        settings(client, headers, "/platform/policy", {"maximum_mode": "authorized"})
    description = GERMAN if language_gate else OPTIONAL
    provider_fixture(monkeypatch, skill, description)
    monkeypatch.setattr(
        "app.ai_provider.provider_request", lambda *_: {"data": [{"id": "fixture-model"}]}
    )
    assert client.post(ROOT + "/integrations/ai/provider/test", headers=headers).is_success
    settings(client, headers, "/preferences/jobs", {"roles": ["Finance"]})
    settings(
        client,
        headers,
        "/discovery/configuration/job-sources",
        {
            "boards": [
                {
                    "adapter": "greenhouse",
                    "account": "agent-fixture",
                    "employer": "Controlled AG",
                    "authorized": True,
                    "enabled": True,
                }
            ]
        },
    )
    settings(
        client,
        headers,
        "/preferences/documents",
        {
            "cv_level": "conservative" if mode == "preparation" else "disabled",
            "formats": ["pdf", "docx"] if mode == "preparation" else ["docx"],
            "require_cv_review": False,
            "attest_original_cv": True,
        },
    )
    original = render_docx(BLOCKS, TEMPLATES["classic"], "de")
    upload = client.post(
        ROOT + "/profile/cv", headers=headers, files={"file": ("profile.docx", original, DOCX)}
    )
    assert upload.is_success, upload.text
    result = client.post(
        ROOT + "/profile/knowledge/personal",
        headers=headers,
        json={
            "value": {"full_name": "Léonie Müller", "email": "leonie@example.com"},
        },
    )
    assert result.is_success, result.text
    settings(
        client,
        headers,
        "/agent/settings",
        {
            "mode": mode,
            "fixture_authorized": True,
            "fixture_interview_available": True,
            "from_time": "00:00",
            "until_time": "00:00",
            "submission_limit": 1,
        },
    )
    if budget_limited:
        settings(client, headers, "/preferences/ai-budgets", {"daily_usd": 0.01})
    venue = "https://applications.careerpilot.test/jobs/finance"
    posting = Posting(
        source="greenhouse",
        external_id="42",
        source_url="https://boards.greenhouse.io/agent-fixture/jobs/42",
        title="Finance Analyst",
        employer="Controlled AG",
        description=f"{SKILL}\n{description}\nApply without a cover letter.",
        application_url=venue,
        availability="active",
        description_status="complete",
    )
    quota_case = expected == "submitted"
    listings = [posting, posting]
    if quota_case:
        listings.append(
            posting.model_copy(
                update={
                    "external_id": "43",
                    "source_url": "https://boards.greenhouse.io/agent-fixture/jobs/43",
                    "application_url": "https://applications.careerpilot.test/jobs/finance-review",
                    "title": "Finance Review Analyst",
                }
            )
        )
    monkeypatch.setattr(discovery, "discover", lambda *_: (listings, 0, len(listings)))

    # Capture delivery at the broker boundary. The scheduler selects the work and the
    # actual task implementations reconcile it. The test does not request individual stages.
    deliveries = []
    for module, task in (
        (discovery, discovery.process),
        (assessment_worker, assessment_worker.process),
        (document_worker, document_worker.process),
        (application_worker, application_worker.execute),
    ):
        if module is application_worker and getenv("CAREERPILOT_AGENT_REAL_SUBMISSION") == "1":
            continue
        monkeypatch.setattr(
            module,
            "publish",
            lambda identifier, task=task: deliveries.append((task, identifier)) or True,
        )
    instant = now()
    monkeypatch.setattr("app.agent_service.now", lambda: instant)
    activated = client.post(ROOT + "/agent/control/activate", headers=headers)
    assert activated.is_success, (activated.text, client.get(ROOT + "/agent").json())
    for _ in range(8):
        operations.dispatch.run()
        pending, deliveries[:] = deliveries.copy(), []
        for task, identifier in pending:
            if task != application_worker.execute:
                with engine.connect() as db:
                    trigger = db.scalar(
                        sa.select(runs.c.trigger_type).where(runs.c.id == UUID(str(identifier)))
                    )
                if trigger != "agent":
                    continue
            task.run(str(identifier))
        instant += timedelta(seconds=31)
    vacancies = client.get(ROOT + "/jobs").json()
    assert vacancies["total"] == (2 if quota_case else 1), vacancies
    entries = client.get(ROOT + "/application-executions").json()
    if expected == "submitted" and getenv("CAREERPILOT_AGENT_REAL_SUBMISSION") == "1":
        from time import monotonic, sleep

        deadline = monotonic() + 15
        while monotonic() < deadline and not any(item["state"] == "submitted" for item in entries):
            sleep(0.25)
            entries = client.get(ROOT + "/application-executions").json()

    counts = client.get(ROOT + "/agent").json()["counts"]
    if expected:
        assert len(entries) == (2 if quota_case else 1), (entries, counts)
        matching = [entry for entry in entries if entry["state"] == expected]
        assert len(matching) == 1, entries
        entry = matching[0]
        assert counts["application"] == len(entries)
        if expected == "submitted":
            assert entry["receipt"]["artifacts"][0]["sha256"] == sha256(original).hexdigest()
            assert counts["submission"] == 1
            assert sorted(item["state"] for item in entries) == ["prepared", "submitted"]
        else:
            assert entry["approval"] is None
            assert "submission" not in counts
    else:
        assert not entries
    if mode == "discovery":
        assert counts == {}
    elif mode == "preparation":
        assert counts == {"assessment": 1, "documents": 1}
        (package,) = client.get(ROOT + "/application-packages").json()
        assert package["status"] == "ready"
        assert {file["format"] for file in package["documents"]["cv"]["artifacts"]} == {
            "pdf",
            "docx",
        }
    elif language_gate:
        assert counts == {"assessment": 1}
        detail = client.get(f"{ROOT}/jobs/{vacancies['items'][0]['id']}/assessment").json()
        assert detail["state"] != "qualified"
    if expected == "submitted" and getenv("CAREERPILOT_AGENT_REAL_SUBMISSION") == "1":
        assert client.get(ROOT + "/agent/browser-capacity").json()["limit"] == 1
    elif budget_limited:
        assert counts == {"assessment": 1}
        inbox = client.get(ROOT + "/agent/action-required").json()
        assert any(item["state"] == "budget_blocked" for item in inbox), inbox
    elif mode == "assessment":
        assert counts == {"assessment": 1}
    assert client.post(ROOT + "/agent/control/pause", headers=headers).json()["state"] == "paused"
    assert client.post(ROOT + "/agent/control/stop", headers=headers).json()["state"] == "stopped"
    login(client, account()[0])
    assert client.get(ROOT + "/agent").json()["counts"] == {}
