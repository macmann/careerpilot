"""Controlled JobRovo hardening regressions."""

# ruff: noqa: F811
from datetime import timedelta
from uuid import uuid4

import pytest
from test_applications import FIXTURE, prepare_application, ready_package
from test_assessment import OPTIONAL, SKILL, run_job
from test_documents import prepare
from test_foundation import account, client, login, migrated  # noqa: F401

from app.candidate_jobs import BudgetError, acquire_ai_budget, budget_cost
from app.db import config, engine, now
from app.models import profiles
from app.recruitment_mail import provider_authenticated

ROOT = "/api/v1"


def test_duplicate_authentication_header_cannot_override_gmail_failure():
    headers = [
        {"name": "Authentication-Results", "value": "mx.google.com; dmarc=fail"},
        {"name": "authentication-results", "value": "mx.google.com; dmarc=pass"},
    ]
    assert not provider_authenticated({"payload": {"headers": headers}})
    assert provider_authenticated({"payload": {"headers": headers[1:]}})


def test_ai_workloads_share_platform_budget_lock(account):
    _, first_user, first_workspace = account()
    _, second_user, second_workspace = account()
    with engine.begin() as db:
        owners = [
            db.scalar(
                profiles.insert()
                .values(
                    workspace_id=workspace,
                    owner_user_id=user,
                    display_name="Test member",
                    status="active",
                    locale="en",
                    timezone="UTC",
                    country="",
                    city="",
                    description="",
                )
                .returning(profiles.c.id)
            )
            for user, workspace in ((first_user, first_workspace), (second_user, second_workspace))
        ]
    with engine.begin() as first, engine.begin() as second:
        acquire_ai_budget(first, owners[0])
        with pytest.raises(BudgetError, match="Shared AI is busy"):
            acquire_ai_budget(second, owners[1])


def test_task_daily_limit_blocks_without_spending_other_task_budget():
    budget = {
        "token_limit": None,
        "daily_usd": None,
        "monthly_usd": None,
        "task_daily_usd": {"recruitment": 0.0},
        "pricing": {"known-model": {"input_per_million": 2, "output_per_million": 3}},
    }
    with engine.begin() as db:
        with pytest.raises(BudgetError, match="exhausted"):
            budget_cost(db, uuid4(), budget, "known-model", 100, 100, task="recruitment")
        with pytest.raises(BudgetError, match="configure model pricing"):
            budget_cost(db, uuid4(), budget, "unknown-model", 100, 100, task="recruitment")
        assert budget_cost(db, uuid4(), budget, "known-model", 100, 100, task="browser")


def test_owned_browser_profile_reused_with_bounded_session(client, account, monkeypatch):
    monkeypatch.setattr(config, "application_fixture_enabled", True)
    calls = []

    def runtime(method, path, data=None, **_kwargs):
        calls.append((method, path, data))

    monkeypatch.setattr("app.browser_api.runtime", runtime)
    headers, job, package, _ = ready_package(client, account, monkeypatch, FIXTURE)
    first = prepare_application(client, headers, job, package, FIXTURE, method="fixture_playwright")
    settings = client.get(ROOT + "/preferences/adaptive-browser").json()
    settings.update(max_session_seconds=90, idle_timeout_seconds=45)
    assert client.put(
        ROOT + "/preferences/adaptive-browser", headers=headers, json=settings
    ).is_success
    started = client.post(
        ROOT + "/browser/sessions", headers=headers, json={"application_id": first["id"]}
    )
    assert started.is_success, started.text
    profile = started.json()
    assert profile["profile_id"] == profile["id"]
    assert calls[-1][-1]["max_session_seconds"] == 90
    assert calls[-1][-1]["idle_timeout_seconds"] == 45
    assert client.post(f"{ROOT}/browser/sessions/{profile['id']}/stop", headers=headers).is_success
    default = client.put(
        ROOT + "/browser/default-profile", headers=headers, json={"profile_id": profile["id"]}
    )
    assert default.is_success, default.text
    # Create a second owned execution using the existing qualification and preparation flow.
    second_destination = FIXTURE + "-second"
    imported = client.post(
        ROOT + "/jobs/import-url",
        headers=headers,
        json={
            "title": "Finance Reporting Lead",
            "employer": "Example B GmbH",
            "source_url": "https://www.linkedin.com/jobs/view/98724",
            "application_url": second_destination,
            "description": f"{SKILL}\n{OPTIONAL}",
        },
    )
    assert imported.is_success, imported.text
    second_job = imported.json()["job_id"]
    assert run_job(client, headers, second_job)[1]["state"] == "qualified"
    second_package = prepare(client, headers, second_job)["items"][0]["package_id"]
    second = prepare_application(
        client, headers, second_job, second_package, second_destination, method="fixture_playwright"
    )
    opened = client.post(
        ROOT + "/browser/sessions", headers=headers, json={"application_id": second["id"]}
    )
    assert opened.is_success, opened.text
    assert opened.json()["id"] != profile["id"]
    assert opened.json()["profile_id"] == profile["id"]
    assert calls[-1][-1]["profile_id"] == profile["id"]
    from datetime import datetime

    assert datetime.fromisoformat(opened.json()["expires_at"]) <= now() + timedelta(seconds=90)
    other_headers = login(client, account(role="user")[0])
    assert (
        client.put(
            ROOT + "/preferences/adaptive-browser", headers=other_headers, json={}
        ).status_code
        == 403
    )
    assert client.put(
        ROOT + "/profile",
        headers=other_headers,
        json={
            "display_name": "Other",
            "locale": "en",
            "timezone": "UTC",
            "country": "",
            "city": "",
            "description": "",
        },
    ).is_success
    rejected = client.put(
        ROOT + "/browser/default-profile", headers=other_headers, json={"profile_id": profile["id"]}
    )
    assert rejected.status_code == 404
