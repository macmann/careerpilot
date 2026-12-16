"""Guided setup reuses verified data and requires a separate activation."""

# ruff: noqa: F811
from test_assessment import import_job, setup_candidate
from test_foundation import account, client, login, migrated  # noqa: F401

from app.db import config

ROOT = "/api/v1"
URL = ROOT + "/profile/setup"


def test_resume_and_atomic_save(client, account):
    headers = login(client, account(platform=False)[0])
    initial = client.get(URL).json()
    home = client.get(URL + "/home").json()
    assert home["step"] == initial["step"] == 1 and not initial["confirmed"]
    assert not {"groups", "instructions", "review", "profile"} & home.keys()
    assert client.get(URL + "/processing").json() == []
    change = {"revision": initial["revision"], "step": 3, "minimum": 86, "complete": 2}
    assert client.put(URL, json=change).status_code == 403
    assert client.put(URL, json=change, headers=headers).status_code == 409
    assert client.get(URL).json()["minimum"] is None
    change.update(jobs={"roles": ["Analyst"], "arrangements": ["hybrid"]})
    saved = client.put(URL, json=change, headers=headers).json()
    assert saved["minimum"] == 86 and saved["jobs"]["rules"] == []
    assert saved["jobs"]["unknown_salary"] == "review"
    assert client.put(URL, json=change, headers=headers).status_code == 409
    assert client.get(URL).json()["step"] == 3
    assert client.get(ROOT + "/preferences/onboarding").json() == {"step": 8, "confirmed": False}
    assert "fixture_authorized" not in saved["policy"]
    assert (
        client.put(
            URL, headers=headers, json={"revision": saved["revision"], "step": 2, "complete": 1}
        ).status_code
        == 409
    )
    for mode in ("authorized", "supervised", "autopilot"):
        assert (
            client.put(
                URL, headers=headers, json={"revision": saved["revision"], "mode": mode, "step": 4}
            ).status_code
            == 422
        )
    assert (
        client.post(
            URL + "/activate", headers=headers, json={"review": saved["review"]}
        ).status_code
        == 409
    )
    assert client.put(
        ROOT + "/preferences/onboarding", json={"step": 10}, headers=headers
    ).is_success
    assert client.get(URL).json()["step"] == 1
    login(client, account(platform=False)[0])
    assert not client.get(URL).json()["jobs"]["roles"]


def test_guided_review_and_activation(client, account, monkeypatch):
    headers, _, _ = setup_candidate(client, account)
    monkeypatch.setattr(config, "scheduler_enabled", True)

    def save(**fields):
        current = client.get(URL).json()
        response = client.put(
            URL, headers=headers, json={"revision": current["revision"], **fields}
        )
        assert response.is_success, response.text
        return response.json()

    assert client.post(
        ROOT + "/profile/knowledge/personal",
        headers=headers,
        json={"value": {"full_name": "Mia König"}},
    ).is_success
    assert client.get(URL).json()["step"] == 2
    save(step=3, complete=2, jobs={"roles": ["Analyst"]})
    state = save(step=4, complete=3, mode="assessment")
    assert state["minimum"] == 90 and state["state"] == "stopped"
    complete = save(step=4, complete=4, review=state["review"])
    assert complete["confirmed"] and complete["state"] == "stopped"
    assert (
        client.post(
            URL + "/activate", headers=headers, json={"review": complete["review"]}
        ).status_code
        == 409
    )
    assert client.put(
        ROOT + "/preferences/onboarding", headers=headers, json={"step": 10, "confirmed": True}
    ).is_success
    assert client.get(URL).json()["step"] == 4
    assert save(step=1)["confirmed"]
    monkeypatch.setattr(
        "app.ai_provider.provider_request", lambda *_: {"data": [{"id": "fixture-model"}]}
    )
    assert client.post(ROOT + "/integrations/ai/provider/test", headers=headers).is_success
    assert client.put(
        ROOT + "/discovery/configuration/job-sources",
        headers=headers,
        json={
            "boards": [
                {
                    "adapter": "greenhouse",
                    "account": "synthetic",
                    "employer": "Synthetic",
                    "authorized": True,
                    "enabled": True,
                }
            ]
        },
    ).is_success
    current = client.get(URL).json()
    assert (
        client.post(
            URL + "/activate", headers=headers, json={"review": complete["review"]}
        ).status_code
        == 409
    )
    response = client.post(URL + "/activate", headers=headers, json={"review": current["review"]})
    assert response.json()["state"] == "active", response.text
    running = save(step=2)
    assert running["state"] == "active"
    path = URL + "/preferences"
    patch = {"revision": running["revision"], "minimum": 82}
    assert (
        client.put(path, headers=headers, json={**patch, "mode": "preparation"}).status_code == 409
    )
    updated = client.put(path, headers=headers, json=patch).json()
    assert updated["state"] == "active" and updated["minimum"] == 82
    assert updated["confirmed"] and updated["jobs"] == running["jobs"]
    assert client.put(path, headers=headers, json=patch).status_code == 409
    for action, state in (("pause", "paused"), ("resume", "active"), ("emergency-stop", "stopped")):
        response = client.post(ROOT + "/agent/control/" + action, headers=headers)
        assert response.json()["state"] == state
    policy = {
        "revision": client.get(URL).json()["revision"],
        "mode": "preparation",
        "document_limit": 5,
        "weekdays": [0, 1],
        "from_time": "08:00",
    }
    result = client.put(path, headers=headers, json=policy).json()
    assert result["policy"]["document_limit"] == 5 and result["policy"]["weekdays"] == [0, 1]
    assert result["step"] == 2 and result["state"] == "stopped"


def test_dashboard_period_and_scope(client, account):
    from datetime import UTC, datetime

    from app.outcomes import period_start

    # Berlin midnight and a reporting window crossing the spring DST transition.
    end = datetime(2026, 3, 29, 22, 10, tzinfo=UTC)
    assert period_start(end, "Europe/Berlin", 1) == datetime(2026, 3, 29, 22, tzinfo=UTC)
    assert period_start(end, "Europe/Berlin", 2) == datetime(2026, 3, 28, 23, tzinfo=UTC)
    headers, _, _ = setup_candidate(client, account)
    import_job(client, headers, "English required")
    path = ROOT + "/agent/outcomes"
    assert client.get(path + "?days=31").status_code == 422
    assert client.get(path).json()["counts"]["discovered"] > 0
    login(client, account(platform=False)[0])
    empty = client.get(path).json()
    assert not any(empty["counts"].values())
    assert empty["activity"] == []


def test_only_running_agent_work_is_live(client, account):
    from uuid import uuid4

    from app.db import engine, now
    from app.models import runs

    email, user, workspace = account(platform=False)
    login(client, email)
    with engine.begin() as db:
        identifier = db.scalar(
            runs.insert()
            .values(
                workspace_id=workspace,
                user_id=user,
                run_type="job-assessment",
                trigger_type="agent",
                status="queued",
                correlation_id=uuid4(),
            )
            .returning(runs.c.id)
        )
    assert client.get(ROOT + "/agent").json()["running"] is None
    with engine.begin() as db:
        db.execute(
            runs.update().where(runs.c.id == identifier).values(status="running", started_at=now())
        )
    assert client.get(ROOT + "/agent").json()["running"]["run_type"] == "job-assessment"
    login(client, account(platform=False, workspace=workspace)[0])
    assert client.get(ROOT + "/agent").json()["running"] is None
