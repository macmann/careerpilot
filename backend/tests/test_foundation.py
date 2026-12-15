"""Run against migrated disposable PostgreSQL, Redis and an isolated storage directory."""

import os
from datetime import timedelta
from uuid import uuid4

import pytest

if os.getenv("APP_ENV") != "test":
    pytest.skip("Set APP_ENV=test and configure disposable services", allow_module_level=True)

import sqlalchemy as sa
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr

from alembic import command
from app.db import config, engine, now
from app.main import app
from app.models import (
    audit_events,
    credentials,
    memberships,
    platform_configuration,
    runs,
    schedules,
    sessions,
    users,
    workspaces,
)
from app.operations import diagnose, dispatch
from app.security import bootstrap, hasher
from app.vault import cipher

ORIGIN = {"Origin": config.app_base_url}
PASSWORD = "disposable-passphrase"
NEW_PASSWORD = "another-disposable-passphrase"


@pytest.fixture(scope="module", autouse=True)
def migrated():
    command.upgrade(Config("alembic.ini"), "head")
    command.upgrade(Config("alembic.ini"), "head")
    command.check(Config("alembic.ini"))


@pytest.fixture()
def account():
    # A disposable test owns its shared service configuration.
    with engine.begin() as db:
        db.execute(platform_configuration.delete())

    def create(role="admin", temporary=False, workspace=None, platform=None):
        with engine.begin() as db:
            if workspace is None:
                workspace = db.scalar(
                    workspaces.insert()
                    .values(
                        name="Test workspace",
                        status="active",
                    )
                    .returning(workspaces.c.id)
                )
            email = f"test-{uuid4().hex}@example.com"
            user = db.scalar(
                users.insert()
                .values(
                    email=email,
                    display_name="Test member",
                    password_hash=hasher.hash(PASSWORD),
                    status="active",
                    must_change_password=temporary,
                    platform_admin=role == "admin" if platform is None else platform,
                )
                .returning(users.c.id)
            )
            db.execute(memberships.insert().values(workspace_id=workspace, user_id=user, role=role))
        return email, user, workspace

    return create


@pytest.fixture()
def client():
    with TestClient(
        app, base_url=config.app_base_url, client=(f"test-{uuid4().hex}", 50000)
    ) as test_client:
        yield test_client


def login(client, email, password=PASSWORD):
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}, headers=ORIGIN
    )
    assert response.status_code == 200, response.text
    return {**ORIGIN, "x-csrf-token": response.json()["csrf"]}


def test_health_and_public_restrictions(client):
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}
    assert client.get("/api/v1/health/ready").json() == {"status": "ready"}
    assert client.get("/api/v1/profile").status_code == 401
    assert client.post("/api/v1/auth/register", json={}).status_code == 404


def test_temporary_password_and_session_security(client, account):
    email, user, _ = account(temporary=True)
    with engine.connect() as db:
        assert db.scalar(sa.select(users.c.password_hash).where(users.c.id == user)).startswith(
            "$argon2id$"
        )
    headers = login(client, email)
    original_cookie = client.cookies.get("cp_session")
    assert client.get("/api/v1/profile").status_code == 403
    assert (
        client.post(
            "/api/v1/auth/change-password",
            headers=ORIGIN,
            json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        ).status_code
        == 403
    )
    response = client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 200
    identity = response.json()
    assert identity["must_change_password"] is False
    active_cookie = client.cookies.get("cp_session")
    assert active_cookie and active_cookie != original_cookie
    assert (
        client.get(
            "/api/v1/auth/me", headers={"cookie": f"cp_session={original_cookie}"}
        ).status_code
        == 401
    )
    with engine.connect() as db:
        assert db.scalar(sa.select(users.c.must_change_password).where(users.c.id == user)) is False
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": email, "password": PASSWORD}, headers=ORIGIN
        ).status_code
        == 401
    )
    assert "HttpOnly" in response.headers["Set-Cookie"]
    assert "SameSite=strict" in response.headers["Set-Cookie"]
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 403
    new_headers = {**ORIGIN, "x-csrf-token": response.json()["csrf"]}
    assert client.post("/api/v1/auth/logout", headers=new_headers).status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.get("/api/v1/auth/me", headers={"cookie": f"cp_session={active_cookie}"}).status_code
        == 401
    )
    login(client, email, NEW_PASSWORD)
    with engine.begin() as db:
        db.execute(sessions.update().where(sessions.c.user_id == user).values(expires_at=now()))
    assert client.get("/api/v1/auth/me").status_code == 401


def test_brute_force_and_audit(client, account):
    email, _, _ = account()
    for _ in range(8):
        result = client.post(
            "/api/v1/auth/login", headers=ORIGIN, json={"email": email, "password": "wrong"}
        )
        assert result.status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", headers=ORIGIN, json={"email": email, "password": PASSWORD}
        ).status_code
        == 429
    )
    with engine.connect() as db:
        assert (
            db.scalar(
                sa.select(sa.func.count())
                .select_from(audit_events)
                .where(
                    audit_events.c.event_type == "auth.failed",
                )
            )
            >= 8
        )


def test_profile_settings_credentials_and_file_isolation(client, account):
    email, owner, workspace = account()
    other_email, _, _ = account()
    headers = login(client, email)
    profile = {
        "display_name": "Candidate",
        "locale": "de-DE",
        "timezone": "Europe/Berlin",
        "country": "Germany",
        "city": "Berlin",
        "description": "Candidate profile",
    }
    assert client.put("/api/v1/profile", headers=headers, json=profile).json() == profile
    assert client.get("/api/v1/profile").json() == profile
    prefs = {
        "timezone": "Europe/Berlin",
        "locale": "de-DE",
        "execution_enabled": True,
        "notifications_enabled": True,
        "diagnostic_interval_minutes": 10,
    }
    assert client.put("/api/v1/settings", headers=headers, json=prefs).json() == prefs
    assert client.get("/api/v1/settings").json() == prefs
    secret = "sample-credential"
    result = client.put("/api/v1/credentials/telegram", headers=headers, json={"secret": secret})
    assert result.status_code == 200 and secret not in result.text
    assert secret not in client.get("/api/v1/credentials").text
    with engine.connect() as db:
        value = db.scalar(
            sa.select(credentials.c.encrypted_payload).where(credentials.c.owner_user_id == owner)
        )
        assert secret.encode() not in value
        assert cipher.decrypt(value) == secret
    assert (
        client.put("/api/v1/settings", headers=headers, json={**prefs, "role": "admin"}).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/files", headers=headers, files={"file": ("bad.pdf", b"bad", "application/pdf")}
        ).status_code
        == 415
    )
    pdf = b"%PDF-1.4\n%%EOF"
    receipt = client.post(
        "/api/v1/files", headers=headers, files={"file": ("../sample.pdf", pdf, "application/pdf")}
    )
    assert receipt.status_code == 201, receipt.text
    path = "/api/v1/files/" + receipt.json()["id"]
    download = client.get(path)
    assert download.content == pdf
    assert "attachment" in download.headers["Content-Disposition"]
    assert client.get("/api/v1/files").json()[0]["original_filename"] == "sample.pdf"
    same_workspace_email, _, _ = account(role="user", workspace=workspace)
    standard_headers = login(client, same_workspace_email)
    assert client.get(path).status_code == 404
    assert client.delete(path, headers=standard_headers).status_code == 404
    assert client.get("/api/v1/users").status_code == 403
    assert client.post("/api/v1/admin/diagnostics", headers=standard_headers).status_code == 403
    login(client, other_email)
    assert client.get(path).status_code == 404
    assert client.get("/api/v1/profile").json() is None
    headers = login(client, email)
    assert client.delete(path, headers=headers).status_code == 204
    assert client.get(path).status_code == 404
    assert client.delete("/api/v1/credentials/telegram", headers=headers).status_code == 204
    assert any(
        event["event_type"] == "file.deleted" for event in client.get("/api/v1/audit-events").json()
    )


def test_accounts_cannot_be_managed_across_workspaces(client, account):
    email, _, _ = account()
    _, outsider, _ = account()
    headers = login(client, email)
    result = client.patch(
        f"/api/v1/users/{outsider}", headers=headers, json={"role": "admin", "status": "disabled"}
    )
    assert result.status_code == 404
    result = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "email": f"new-{uuid4().hex}@example.com",
            "password": PASSWORD,
            "display_name": "New user",
        },
    )
    assert result.status_code == 201
    assert (
        client.patch(
            f"/api/v1/users/{result.json()['id']}",
            headers=headers,
            json={"role": "user", "status": "disabled"},
        ).status_code
        == 404
    )
    isolated = client.patch(
        f"/api/v1/platform/users/{result.json()['id']}",
        headers=headers,
        json={"status": "disabled"},
    )
    assert isolated.status_code == 200


def test_diagnostic_execution_and_schedule(client, account, monkeypatch):
    email, user, _ = account()
    headers = login(client, email)
    deliveries = []
    monkeypatch.setattr(
        "app.operations.diagnose.apply_async", lambda args, **_: deliveries.append(args[0])
    )
    result = client.post("/api/v1/admin/diagnostics", headers=headers)
    assert result.status_code == 202
    run_id = result.json()["id"]
    assert deliveries == [run_id]
    assert client.get(f"/api/v1/executions/{run_id}").json()["status"] == "queued"
    assert client.post("/api/v1/admin/diagnostics", headers=headers).status_code == 409
    diagnose.run(run_id)
    diagnose.run(run_id)
    completed = client.get(f"/api/v1/executions/{run_id}").json()
    assert completed["status"] == "succeeded" and all(completed["result"].values())
    schedule = {"enabled": True, "interval_minutes": 1, "timezone": "Europe/Berlin"}
    assert client.put("/api/v1/schedules", headers=headers, json=schedule).json() == schedule
    saved = client.get("/api/v1/schedules").json()
    assert {key: saved[key] for key in schedule} == schedule
    assert saved["next_execution_at"]
    assert saved["last_execution_at"] is None
    with engine.begin() as db:
        db.execute(
            schedules.update()
            .where(schedules.c.user_id == user)
            .values(
                next_execution_at=now() - timedelta(seconds=1),
            )
        )
    dispatch.run()
    dispatch.run()
    with engine.connect() as db:
        scheduled = (
            db.execute(
                sa.select(runs).where(
                    runs.c.user_id == user,
                    runs.c.trigger_type == "scheduled",
                )
            )
            .mappings()
            .one()
        )
        assert scheduled.status == "queued"
    diagnose.run(str(scheduled.id))
    assert client.get(f"/api/v1/executions/{scheduled.id}").json()["status"] == "succeeded"
    assert (
        client.put(
            "/api/v1/schedules", headers=headers, json={**schedule, "enabled": False}
        ).status_code
        == 200
    )
    preferences = client.get("/api/v1/settings").json()
    preferences["diagnostic_interval_minutes"] = 20
    assert client.put("/api/v1/settings", headers=headers, json=preferences).status_code == 200
    assert client.get("/api/v1/schedules").json()["next_execution_at"] is None


def test_bootstrap_is_idempotent_and_production_cookie_is_secure(client, account, monkeypatch):
    bootstrap_email = config.initial_admin_email.lower()
    with engine.connect() as db:
        query = sa.select(users.c.password_hash).where(users.c.email == bootstrap_email)
        original = db.scalar(query)
    assert original
    monkeypatch.setattr(config, "initial_admin_password", SecretStr(NEW_PASSWORD))
    bootstrap()
    with engine.connect() as db:
        assert db.scalar(query) == original

    email, _, _ = account()
    monkeypatch.setattr(config, "app_env", "production")
    response = client.post(
        "/api/v1/auth/login", headers=ORIGIN, json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    assert "Secure" in response.headers["Set-Cookie"]


def test_scheduler_heartbeat_follows_a_successful_dispatch(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from celery.beat import PersistentScheduler

    from app import beat

    scheduler = object.__new__(beat.HealthScheduler)
    entry = SimpleNamespace(task="careerpilot.dispatch")
    publish = Mock()
    publish.side_effect = [RuntimeError("broker unavailable"), None]
    monkeypatch.setattr(PersistentScheduler, "apply_async", publish)
    ready = Mock(return_value="test-generation")
    heartbeat = Mock()
    monkeypatch.setattr(beat, "mark_ready", ready)
    monkeypatch.setattr(beat.redis, "set", heartbeat)
    with pytest.raises(RuntimeError, match="broker unavailable"):
        scheduler.apply_async(entry)
    ready.assert_not_called()
    heartbeat.assert_not_called()
    scheduler.apply_async(entry)
    ready.assert_called_once_with("scheduler")
    heartbeat.assert_called_once_with(beat.SCHEDULER_KEY, "test-generation", ex=35)
