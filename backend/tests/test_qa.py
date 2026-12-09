# ruff: noqa: F811
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from test_foundation import PASSWORD, account, migrated  # noqa: F401

from app.db import config, engine
from app.models import sessions, users, workspaces
from app.qa import guard, redis
from app.qa_models import qa_runs
from app.qa_runner import email_for, finish, provision, select_run, update

ROOT = "/api/v1/admin/qa"


@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setattr(config, "app_base_url", "https://qa.example.com")
    monkeypatch.setattr(config, "qa_enabled", True)
    monkeypatch.setattr(redis, "exists", lambda *_: 1)
    with TestClient(
        app, base_url=config.app_base_url, client=(f"test-{uuid4().hex}", 50000)
    ) as http:
        yield http


def login(client, email, password=PASSWORD):
    origin = {"origin": config.app_base_url}
    response = client.post(
        "/api/v1/auth/login", headers=origin, json={"email": email, "password": password}
    )
    assert response.status_code == 200
    return {**origin, "x-csrf-token": response.json()["csrf"]}


def test_qa_permissions_queue_and_reports(client, account):
    ordinary, _, _ = account(role="user")
    login(client, ordinary)
    assert client.get(ROOT).status_code == 403
    admin, _, workspace = account()
    headers = login(client, admin)
    assert client.post(ROOT + "/runs", json={"mode": "smoke"}).status_code == 403
    queued = client.post(ROOT + "/runs", headers=headers, json={"mode": "smoke"})
    assert queued.status_code == 202, queued.text
    identifier = queued.json()["id"]
    try:
        assert (
            client.post(ROOT + "/runs", headers=headers, json={"mode": "full"}).status_code == 409
        )
        with engine.begin() as db:
            update(
                db,
                UUID(identifier),
                diagnostics={
                    "exit_code": 127,
                    "failure_stage": "playwright-driver",
                    "runtime_error": "Playwright driver requires libatomic.so.1.",
                },
            )
        report = client.get(f"{ROOT}/runs/{identifier}/report/html")
        assert report.status_code == 200 and report.headers["content-disposition"].startswith(
            "attachment"
        )
        assert "sandbox" in report.headers["content-security-policy"]
        assert "Subprocess exit code: 127" in report.text
        assert "Failure stage: playwright-driver" in report.text
        assert (
            client.get(f"{ROOT}/runs/{identifier}/report/json").json()["diagnostics"]["exit_code"]
            == 127
        )
        outsider, _, _ = account()
        login(client, outsider)
        assert client.get(f"{ROOT}/runs/{identifier}/report/md").status_code == 404
        assert client.get(f"{ROOT}/runs/{identifier}/evidence/signin").status_code == 404
        headers = login(client, admin)
        assert (
            client.post(f"{ROOT}/runs/{identifier}/cancel", headers=headers).json()["status"]
            == "cancelling"
        )
    finally:
        with engine.begin() as db:
            db.execute(qa_runs.delete().where(qa_runs.c.workspace_id == workspace))


def test_qa_temporary_accounts_cannot_recurse_and_are_revoked(client, account):
    admin, _, workspace = account()
    headers = login(client, admin)
    queued = client.post(ROOT + "/runs", headers=headers, json={"mode": "smoke"})
    identifier = UUID(queued.json()["id"])
    try:
        with engine.begin() as db:
            update(db, identifier, status="preparing")
        _, accounts = provision(identifier)
        login(client, *accounts["user"])
        assert client.get(ROOT).status_code == 403
        with engine.begin() as db:
            run = select_run(db, identifier)
            assert run.test_workspace_id != workspace
            # Verify admin-specific recursive guard independently of role authorization.
            with pytest.raises(HTTPException, match="QA test workspaces"):
                guard(db, SimpleNamespace(workspace_id=run.test_workspace_id))
            encoded = db.scalar(
                sa.select(users.c.password_hash).where(
                    users.c.email == email_for(identifier, "user")
                )
            )
            assert encoded.startswith("$argon2id$") and accounts["user"][1] not in encoded
            finish(db, run, "interrupted")
            assert (
                db.scalar(
                    sa.select(workspaces.c.status).where(workspaces.c.id == run.test_workspace_id)
                )
                == "disabled"
            )
            assert (
                db.scalar(
                    sa.select(sa.func.count())
                    .select_from(sessions)
                    .where(sessions.c.workspace_id == run.test_workspace_id)
                )
                == 0
            )
            assert select_run(db, identifier).status == "interrupted"
        assert client.get("/api/v1/auth/me").status_code == 401
    finally:
        with engine.begin() as db:
            db.execute(qa_runs.delete().where(qa_runs.c.workspace_id == workspace))


def test_qa_retention_removes_only_expired_evidence(client, account, monkeypatch, tmp_path):
    from datetime import timedelta

    from app import qa_runner
    from app.db import now

    monkeypatch.setattr(qa_runner, "ROOT", tmp_path)
    email, user, workspace = account()
    login(client, email)
    with engine.begin() as db:
        identifiers = []
        for days_ago in (2, 0):
            identifiers.append(
                db.scalar(
                    qa_runs.insert()
                    .values(
                        workspace_id=workspace,
                        user_id=user,
                        status="completed",
                        mode="smoke",
                        origin=config.app_base_url,
                        revision="test",
                        retention_days=1,
                        telegram=False,
                        results=[],
                        finished_at=now() - timedelta(days=days_ago),
                    )
                    .returning(qa_runs.c.id)
                )
            )
        expired, current = identifiers
        for identifier in identifiers:
            directory = tmp_path / str(identifier)
            directory.mkdir()
            (directory / "signin.png").write_bytes(b"synthetic")
        qa_runner.cleanup_expired(db)
        assert not (tmp_path / str(expired)).exists()
        assert (tmp_path / str(current) / "signin.png").exists()
        assert db.scalar(sa.select(qa_runs.c.id).where(qa_runs.c.id == expired)) is None
        assert select_run(db, current).status == "completed"
        db.execute(qa_runs.delete().where(qa_runs.c.id == current))


def test_optional_ai_analysis_is_bounded_and_preserves_outcome(client, account, monkeypatch):
    from app import qa_analysis
    from app.models import runs

    email, _, _ = account()
    headers = login(client, email)
    queued = client.post(
        ROOT + "/runs", headers=headers, json={"mode": "smoke", "ai_analysis": True}
    )
    identifier = UUID(queued.json()["id"])
    try:
        with engine.begin() as db:
            row = select_run(db, identifier)
            results = row.results
            results[0].update(status="FAIL", detail="private diagnostics excluded")
            update(db, identifier, status="running", results=results)
        monkeypatch.setattr(qa_analysis, "candidate", lambda *_: uuid4())
        monkeypatch.setattr(
            qa_analysis,
            "plan",
            lambda *_: {
                "model": "controlled",
                "fallback": "unused",
                "max_output_tokens": 2000,
                "timeout_seconds": 45,
            },
        )
        monkeypatch.setattr(
            qa_analysis,
            "configuration",
            lambda *_: {
                "pricing": {"controlled": {}},
                "daily_usd": 1,
                "monthly_usd": None,
            },
        )
        monkeypatch.setattr(
            qa_analysis, "stored_key", lambda *_: qa_analysis.cipher.encrypt("controlled-key")
        )

        def metered(_db, _owner, _run, task, settings, _key, messages, *, validate, allowance):
            assert task == "qa-analysis" and allowance["calls"] == 1
            assert settings["fallback"] is None
            assert settings["max_output_tokens"] == 500 and settings["timeout_seconds"] == 15
            assert "private diagnostics excluded" not in messages[1]["content"]
            return validate(
                {"root_cause": "Controlled", "severity": "major", "remediation": "Review fixture."}
            ), "controlled"

        monkeypatch.setattr(qa_analysis, "infer", metered)
        qa_analysis.analyze(identifier)
        with engine.begin() as db:
            run = select_run(db, identifier)
            assert run.analysis["status"] == "PASS"
            assert run.results[0]["status"] == "FAIL"
    finally:
        with engine.begin() as db:
            db.execute(runs.delete().where(runs.c.correlation_id == identifier))
            db.execute(qa_runs.delete().where(qa_runs.c.id == identifier))
