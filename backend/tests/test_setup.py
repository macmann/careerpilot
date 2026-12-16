"""Guided setup reuses verified data and requires a separate activation."""

# ruff: noqa: F811
from test_assessment import setup_candidate
from test_foundation import account, client, login, migrated  # noqa: F401

from app.db import config

ROOT = "/api/v1"
URL = ROOT + "/profile/setup"


def test_resume_and_atomic_save(client, account):
    headers = login(client, account(platform=False)[0])
    initial = client.get(URL).json()
    assert initial["step"] == 1 and not initial["confirmed"]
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
    assert save(step=2)["state"] == "active"
