# ruff: noqa: F811
"""Controlled multi-user platform tests using disposable PostgreSQL and Redis."""

import json
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from test_foundation import NEW_PASSWORD, ORIGIN, account, client, login, migrated  # noqa: F401

from app import candidate_jobs, gmail, recruitment_api
from app.candidate import candidate
from app.db import config, engine, now
from app.integration_store import Meter, lookup
from app.main import app
from app.models import ai_usage, runs, users
from app.vault import cipher

API = "/api/v1"


@pytest.fixture
def actors(account, client):
    admin, admin_id, _ = account()
    with engine.begin() as db:
        db.execute(users.update().where(users.c.id == admin_id).values(platform_admin=True))
    headers = login(client, admin)
    with (
        TestClient(app, base_url=config.app_base_url, client=("candidate-a", 50000)) as first,
        TestClient(app, base_url=config.app_base_url, client=("candidate-b", 50001)) as second,
    ):
        others = []
        for browser in (first, second):
            email = f"candidate-{uuid4().hex}@example.com"
            provision = client.post(
                f"{API}/platform/users",
                headers=headers,
                json={"email": email, "display_name": "Candidate"},
            )
            assert provision.status_code == 201, provision.text
            password = provision.json()["temporary_password"]
            temporary = login(browser, email, password)
            assert browser.get(f"{API}/profile").status_code == 403
            swap = browser.post(
                f"{API}/auth/change-password",
                headers=temporary,
                json={"current_password": password, "new_password": NEW_PASSWORD},
            )
            assert swap.status_code == 200, swap.text
            identity = swap.json()
            assert not identity["platform_admin"]
            csrf = {**ORIGIN, "x-csrf-token": identity["csrf"]}
            others.append((browser, csrf, identity))
        yield (client, headers), *others


def test_private_workspaces_and_explicit_authority(actors, account):
    (admin, admin_headers), (first, first_headers, a), (second, second_headers, b) = actors
    assert a["workspace_id"] != b["workspace_id"]
    assert admin.get(f"{API}/auth/me").json()["workspace_id"] not in {
        a["workspace_id"],
        b["workspace_id"],
    }
    assert admin.get(f"{API}/platform/users").status_code == 200
    assert admin.get(f"{API}/platform/overview").status_code == 200
    for browser, headers, name in (
        (first, first_headers, "Candidate A"),
        (second, second_headers, "Candidate B"),
    ):
        saved = browser.put(
            f"{API}/profile",
            headers=headers,
            json={
                "display_name": name,
                "timezone": "UTC",
                "locale": "en",
                "country": "",
                "city": "",
                "description": "",
            },
        )
        assert saved.status_code == 200, saved.text
        preferences = browser.put(
            f"{API}/preferences/jobs", headers=headers, json={"roles": [name]}
        )
        assert preferences.status_code == 200, preferences.text
    assert first.get(f"{API}/profile").json()["display_name"] == "Candidate A"
    assert first.get(f"{API}/preferences/jobs").json()["roles"] == ["Candidate A"]
    document = second.post(
        f"{API}/files",
        headers=second_headers,
        files={"file": ("sample.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")},
    )
    assert document.status_code == 201, document.text
    assert first.get(f"{API}/files/{document.json()['id']}").status_code == 404
    assert admin.get(f"{API}/files/{document.json()['id']}").status_code == 404
    for path in (
        "/platform/users",
        "/platform/providers",
        "/admin/qa",
        "/integrations/ai/provider",
        "/preferences/ai-routing",
    ):
        assert first.get(API + path).status_code == 403
    assert (
        first.patch(
            f"{API}/platform/users/{a['id']}",
            headers=first_headers,
            json={"status": "active", "platform_admin": True},
        ).status_code
        == 403
    )
    workspace_admin, _, _ = account(role="admin", platform=False)
    with TestClient(app, base_url=config.app_base_url) as browser:
        login(browser, workspace_admin)
        assert browser.get(f"{API}/admin/qa").status_code == 403
    assert (
        admin.patch(
            f"{API}/platform/users/{a['id']}", headers=admin_headers, json={"status": "disabled"}
        ).status_code
        == 200
    )
    assert first.get(f"{API}/profile").status_code == 401
    assert second.get(f"{API}/profile").status_code == 200


def make_profile(db, identity, name="Candidate"):
    return candidate(
        db,
        SimpleNamespace(
            workspace_id=UUID(identity["workspace_id"]),
            user_id=UUID(identity["id"]),
            display_name=name,
        ),
        create=True,
    )


def test_shared_ai_quotas_and_account_revocation(actors, monkeypatch):
    (admin, admin_headers), (first, _, a), (_, _, b) = actors
    provider = admin.put(
        f"{API}/integrations/ai/provider",
        headers=admin_headers,
        json={"enabled": True, "default_model": "synthetic", "api_key": "test-key"},
    )
    assert provider.status_code == 200, provider.text
    assert "test-key" not in provider.text
    budget = admin.put(
        f"{API}/preferences/ai-budgets",
        headers=admin_headers,
        json={
            "daily_usd": 1,
            "pricing": {"synthetic": {"input_per_million": 1, "output_per_million": 1}},
        },
    )
    assert budget.status_code == 200, budget.text
    assert (
        admin.put(
            f"{API}/platform/users/{a['id']}/allowance",
            headers=admin_headers,
            json={"daily_requests": 1},
        ).status_code
        == 200
    )
    with engine.begin() as db:
        db.execute(ai_usage.update().values(created_at=now() - timedelta(days=40)))
    calls = []

    def provider_reply(url, key, *args):
        calls.append((url, key))
        return {
            "choices": [{"message": {"content": json.dumps({"ok": True})}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }

    monkeypatch.setattr(candidate_jobs, "provider_request", provider_reply)
    with engine.begin() as db:
        owners = [make_profile(db, identity) for identity in (a, b)]
        for identity, owner in zip((a, b), owners, strict=True):
            run_id = db.scalar(
                runs.insert()
                .values(
                    workspace_id=UUID(identity["workspace_id"]),
                    user_id=UUID(identity["id"]),
                    run_type="preference-interpretation",
                    correlation_id=uuid4(),
                    status="running",
                    trigger_type="manual",
                )
                .returning(runs.c.id)
            )
            route = candidate_jobs.plan(db, owner, "preference-interpretation")
            key = cipher.decrypt(candidate_jobs.stored_key(db, None))
            args = (
                db,
                owner,
                SimpleNamespace(id=run_id),
                "preference-interpretation",
                route,
                key,
                [],
            )
            assert candidate_jobs.infer(*args)[0] == {"ok": True}
            if identity == a:
                with pytest.raises(candidate_jobs.BudgetError, match="request allowance"):
                    candidate_jobs.infer(*args)
        metered_owners = db.scalars(
            sa.select(ai_usage.c.candidate_id).where(ai_usage.c.candidate_id.in_(owners))
        ).all()
        assert sorted(metered_owners) == sorted(owners)
    assert len(calls) == 2
    assert first.get(f"{API}/platform/usage").json()["today"]["requests"] == 1
    assert (
        admin.put(
            f"{API}/preferences/ai-budgets",
            headers=admin_headers,
            json={
                "daily_usd": 0,
                "pricing": {"synthetic": {"input_per_million": 1, "output_per_million": 1}},
            },
        ).status_code
        == 200
    )
    with engine.begin() as db, pytest.raises(candidate_jobs.BudgetError, match="exhausted"):
        candidate_jobs.budget_cost(
            db,
            owners[1],
            candidate_jobs.configuration(db, owners[1], "ai-budgets"),
            "synthetic",
            10,
            10,
        )
    assert (
        admin.patch(
            f"{API}/platform/users/{a['id']}", headers=admin_headers, json={"status": "disabled"}
        ).status_code
        == 200
    )
    with engine.begin() as db, pytest.raises(candidate_jobs.ProviderError, match="unavailable"):
        candidate_jobs.plan(db, owners[0], "preference-interpretation")


def test_shared_discovery_and_oauth_scope(actors, monkeypatch):
    (admin, admin_headers), (first, first_headers, a), (second, second_headers, b) = actors
    ids = []
    for provider, settings, secret in (
        ("arbeitnow", {"daily_limit": 2}, None),
        ("gmail", {"client_id": "platform-client"}, "synthetic-client-secret"),
    ):
        setup = admin.put(
            f"{API}/platform/providers/{provider}",
            headers=admin_headers,
            json={
                "name": provider,
                "provider": provider,
                "enabled": True,
                "authorized": True,
                "settings": settings,
                "secret": secret,
            },
        )
        assert setup.status_code == 200, setup.text
        assert "synthetic-client-secret" not in setup.text
        current = []
        for browser, csrf, identity in ((first, first_headers, a), (second, second_headers, b)):
            subscribed = browser.post(
                f"{API}/integrations",
                headers=csrf,
                json={
                    "name": provider,
                    "provider": provider,
                    "enabled": True,
                    "authorized": True,
                    "settings": {"mailbox_email": identity["email"]} if provider == "gmail" else {},
                },
            )
            assert subscribed.status_code == 201, subscribed.text
            current.append(UUID(subscribed.json()["id"]))
        ids.append(current)
    with engine.begin() as db:
        owners = [make_profile(db, identity) for identity in (a, b)]
        rows = [
            lookup(db, owner, identifier) for owner, identifier in zip(owners, ids[0], strict=True)
        ]

    def fake_pages(meter, _row, _secret, _query):
        meter.reserve("controlled-platform-test")
        meter.count += 1
        yield [], 0

    monkeypatch.setattr("app.integration_api.pages", fake_pages)
    test = admin.post(f"{API}/platform/providers/arbeitnow/test", headers=admin_headers)
    assert test.status_code == 200 and test.json()["status"] == "connected", test.text
    assert Meter(owners[0], rows[0]).reserve("controlled-check")
    with pytest.raises(gmail.IntegrationError, match="quota"):
        Meter(owners[1], rows[1]).reserve("controlled-check")
    callback = first.post(f"{API}/integrations/gmail/{ids[1][0]}/connect", headers=first_headers)
    assert callback.status_code == 200, callback.text
    query = parse_qs(urlsplit(callback.json()["url"]).query)
    assert query["client_id"] == ["platform-client"]
    assert query["scope"] == [gmail.SCOPE]
    assert (
        second.post(
            f"{API}/integrations/gmail/{ids[1][0]}/connect", headers=second_headers
        ).status_code
        == 404
    )
    monkeypatch.setattr(
        gmail,
        "oauth_token",
        lambda data: {
            "access_token": "fixture",
            "refresh_token": "fixture",
            "expires_at": "2099-01-01T00:00:00+00:00",
        },
    )
    monkeypatch.setattr(
        gmail,
        "request",
        lambda *args, **kwargs: (
            json.dumps({"emailAddress": a["email"]}).encode(),
            {},
        ),
    )
    path = f"{API}/integrations/gmail/callback"
    params = {"state": query["state"][0], "code": "synthetic"}
    denied = second.get(path, params=params, follow_redirects=False)
    assert denied.headers["location"].endswith("gmail=error")
    accepted = first.get(path, params=params, follow_redirects=False)
    assert accepted.headers["location"].endswith("gmail=connected")
    replay = first.get(path, params=params, follow_redirects=False)
    assert replay.headers["location"].endswith("gmail=error")
    assert len(first.get(f"{API}/integrations/gmail").json()["mailboxes"]) == 1
    assert second.get(f"{API}/integrations/gmail").json()["mailboxes"] == []


def test_shared_telegram_pairs_independent_chats(actors, monkeypatch):
    from app import telegram_delivery

    (admin, admin_headers), (first, first_headers, _), (second, second_headers, _) = actors
    monkeypatch.setattr(
        telegram_delivery, "call", lambda *args: {"username": "SyntheticJobRovoBot", "is_bot": True}
    )
    bot = admin.put(
        f"{API}/platform/telegram",
        headers=admin_headers,
        json={"token": "123456:abcdefghijklmnopqrstuv"},
    )
    assert bot.status_code == 200, bot.text
    updates = []
    for index, (browser, csrf) in enumerate(
        ((first, first_headers), (second, second_headers)), start=1
    ):
        assert (
            browser.put(
                f"{API}/recruitment/telegram", headers=csrf, json={"enabled": True}
            ).status_code
            == 200
        )
        init = browser.post(f"{API}/recruitment/telegram/pair", headers=csrf)
        code = parse_qs(urlsplit(init.json()["url"]).query)["start"][0]
        updates.append(
            {
                "update_id": index,
                "message": {
                    "chat": {"type": "private", "id": index},
                    "from": {"id": index},
                    "text": f"/start {code}",
                },
            }
        )
    monkeypatch.setattr(recruitment_api, "call", lambda *args: updates)
    for browser, csrf in ((first, first_headers), (second, second_headers)):
        assert browser.post(f"{API}/recruitment/telegram/pair/check", headers=csrf).json()["paired"]
