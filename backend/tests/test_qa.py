# ruff: noqa: F811
from types import SimpleNamespace
from unittest.mock import MagicMock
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


def test_authentication_failed_step_appears_in_private_reports(client, account):
    admin, _, workspace = account()
    headers = login(client, admin)
    queued = client.post(
        ROOT + "/runs",
        headers=headers,
        json={"mode": "selected", "modules": ["authentication"]},
    )
    identifier = UUID(queued.json()["id"])
    try:
        with engine.begin() as db:
            row = select_run(db, identifier)
            results = row.results
            session = next(item for item in results if item["id"] == "session")
            session.update(status="FAIL", step="logout", expected="HTTP 204", detail="HTTP 403")
            update(db, identifier, results=results)
        base = f"{ROOT}/runs/{identifier}/report"
        assert "Failed step: logout" in client.get(base + "/md").text
        assert "HTTP 204" in client.get(base + "/html").text
        results = client.get(base + "/json").json()["results"]
        assert next(item for item in results if item["id"] == "session")["detail"] == "HTTP 403"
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


def test_full_qa_gates_and_owned_failed_regression(client, account):
    admin, _, workspace = account()
    headers = login(client, admin)
    queued = client.post(ROOT + "/runs", headers=headers, json={"mode": "full"})
    assert queued.status_code == 202
    run = queued.json()
    source = UUID(run["id"])
    try:
        by_id = {item["id"]: item for item in run["results"]}
        assert by_id["migration"]["status"] == "BLOCKED"
        assert by_id["integrations"]["layer"] == "authorized-live"
        assert run["summary"]["execution_coverage"] == 0
        assert run["summary"]["release_ready"] is False
        with engine.begin() as db:
            row = select_run(db, source)
            results = row.results
            for item in results:
                if item["id"] == "roles":
                    item.update(status="FAIL", classification="application assertion")
                elif item["id"] == "health":
                    item["status"] = "PASS"
            update(db, source, results=results)
            finish(db, select_run(db, source), "completed")
        report = client.get(f"{ROOT}/runs/{source}/report/json").json()
        assert report["summary"]["executed"] == 2
        assert report["summary"]["executed_pass_rate"] == 0.5
        assert report["summary"]["gates"]["isolation"] == "FAIL"
        assert report["summary"]["gates"]["migration"] == "INCOMPLETE"
        markdown = client.get(f"{ROOT}/runs/{source}/report/md").text
        assert "## Codex remediation" in markdown and "Execution coverage" in markdown
        payload = {"mode": "regression", "source_run": str(source)}
        outsider, _, _ = account()
        assert (
            client.post(ROOT + "/runs", headers=login(client, outsider), json=payload).status_code
            == 404
        )
        headers = login(client, admin)
        assert (
            client.post(
                ROOT + "/runs", headers=headers, json={**payload, "scenarios": ["health"]}
            ).status_code
            == 422
        )
        retry = client.post(
            ROOT + "/runs", headers=headers, json={**payload, "scenarios": ["roles"]}
        )
        assert retry.status_code == 202
        assert [item["id"] for item in retry.json()["results"]] == ["roles"]
        assert retry.json()["summary"]["release_ready"] is False
    finally:
        with engine.begin() as db:
            db.execute(qa_runs.delete().where(qa_runs.c.workspace_id == workspace))


def test_qa_peer_identity_disabled_and_timeout_is_environment_failure(client, account):
    admin, _, workspace = account()
    headers = login(client, admin)
    identifier = UUID(
        client.post(ROOT + "/runs", headers=headers, json={"mode": "full"}).json()["id"]
    )
    try:
        with engine.begin() as db:
            update(db, identifier, status="preparing")
        _, accounts = provision(identifier)
        login(client, *accounts["peer"])
        assert client.get("/api/v1/auth/me").json()["platform_admin"] is False
        assert client.get(ROOT).status_code == 403
        with engine.begin() as db:
            row = select_run(db, identifier)
            assert len({row.workspace_id, row.test_workspace_id, row.peer_workspace_id}) == 3
            results = row.results
            results[0]["status"] = "RUNNING"
            update(db, identifier, results=results)
            finish(
                db,
                select_run(db, identifier),
                "failed",
                "Scenario timed out",
                {"failure_stage": "scenario-timeout"},
            )
            ended = select_run(db, identifier)
            assert ended.results[0]["status"] == "BLOCKED"
            assert ended.results[0]["classification"] == "environment failure"
            assert any(item["status"] == "NOT RUN" for item in ended.results)
            assert (
                db.scalar(
                    sa.select(workspaces.c.status).where(workspaces.c.id == row.peer_workspace_id)
                )
                == "disabled"
            )
        assert client.get("/api/v1/auth/me").status_code == 401
    finally:
        with engine.begin() as db:
            db.execute(qa_runs.delete().where(qa_runs.c.workspace_id == workspace))


def test_qa_completion_enqueues_notification_only_on_opt_in(client, account, monkeypatch):
    from app import candidate, telegram_delivery

    owner = uuid4()
    notifications = []
    monkeypatch.setattr(candidate, "candidate", lambda *_: owner)
    monkeypatch.setattr(
        telegram_delivery, "enqueue", lambda _db, *items: notifications.append(items)
    )
    admin, _, workspace = account()
    headers = login(client, admin)
    try:
        for enabled in (False, True):
            queued = client.post(
                ROOT + "/runs", headers=headers, json={"mode": "smoke", "telegram": enabled}
            )
            assert queued.status_code == 202
            identifier = UUID(queued.json()["id"])
            with engine.begin() as db:
                finish(db, select_run(db, identifier), "cancelled")
        ((recipient, event, category, message),) = notifications
        assert (recipient, event, category) == (owner, f"qa:{identifier}", "qa")
        assert "NOT RUN" in message and "/administration?tab=debug#qa" in message
    finally:
        with engine.begin() as db:
            db.execute(qa_runs.delete().where(qa_runs.c.workspace_id == workspace))


def test_runner_startup_failure_clears_old_readiness(monkeypatch, tmp_path):
    from app import qa_runner

    marker = tmp_path / "ready"
    marker.write_text("previous")
    monkeypatch.setattr(qa_runner, "READY_FILE", marker)
    monkeypatch.setattr(qa_runner, "ROOT", tmp_path)
    monkeypatch.setattr(qa_runner, "Path", MagicMock())
    monkeypatch.setattr(config, "qa_enabled", True)
    monkeypatch.setattr(config, "app_base_url", "https://qa.example.com")
    monkeypatch.setattr(
        qa_runner, "smoke", MagicMock(side_effect=RuntimeError("private startup output"))
    )
    publish = MagicMock()
    monkeypatch.setattr(qa_runner.redis, "set", publish)
    with pytest.raises(SystemExit, match="runtime smoke failed"):
        qa_runner.run_forever()
    assert not marker.exists()
    publish.assert_not_called()


def test_active_scenarios_refresh_the_same_readiness_lease(monkeypatch):
    from app import qa_runner

    identifier = uuid4()
    run = SimpleNamespace(
        id=identifier, status="running", results=[], started_at=None, created_at=None
    )
    child = MagicMock()
    child.poll.side_effect = [None, None, 0]
    child.returncode = 0
    operations = (
        (qa_runner.subprocess, "Popen", MagicMock(return_value=child)),
        (qa_runner, "drain_output", MagicMock()),
        (qa_runner.os, "set_blocking", MagicMock()),
        (qa_runner.os, "killpg", MagicMock()),
        (qa_runner.time, "sleep", MagicMock()),
        (qa_runner, "select_run", MagicMock(return_value=run)),
        (qa_runner, "update", MagicMock()),
        (qa_runner, "finish", MagicMock()),
        (qa_runner, "engine", MagicMock()),
    )
    for owner, name, stub in operations:
        monkeypatch.setattr(owner, name, stub)
    publish = MagicMock()
    monkeypatch.setattr(qa_runner.redis, "set", publish)
    qa_runner.supervise(run, "current-runner")
    assert publish.call_count == 3
    for call in publish.call_args_list:
        assert call.args == (qa_runner.HEARTBEAT, "current-runner")
        assert call.kwargs == {"ex": qa_runner.HEARTBEAT_TTL}
    assert qa_runner.finish.call_args.args[2] == "completed"
