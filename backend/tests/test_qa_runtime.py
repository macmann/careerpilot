import os
import subprocess
import sys
from unittest.mock import MagicMock

import pytest
from redis import Redis
from redis.exceptions import RedisError

from app import qa_runtime
from app.qa_runtime import ChildDiagnostics, deployment_revision


def test_child_diagnostics_keep_only_fixed_stages_and_sanitized_errors():
    capture = ChildDiagnostics()
    capture.observe(b"password=example-private\nJOBROVO_QA_STAGE:playwright-")
    capture.observe(b"driver\n/app/qa-python/playwright/driver/node: error while loading ")
    capture.observe(b"shared libraries: libatomic.so.1: cannot open shared object file")
    assert capture.failure_stage == "playwright-driver"
    assert capture.detail == (
        "Playwright driver requires libatomic.so.1. Rebuild the QA image with libatomic1."
    )
    capture.observe(b"\nJOBROVO_QA_STAGE:unsanctioned\n" + b"x" * 8192)
    assert capture.failure_stage == "playwright-driver"
    assert len(capture.overlap) <= 512
    assert "example-private" not in capture.detail


def test_revision_prefers_commit_override_and_uses_baked_revision(tmp_path):
    revision = tmp_path / "revision"
    assert deployment_revision("", revision) == "unknown"
    revision.write_text("a" * 40 + "\n")
    assert deployment_revision("unknown", revision) == "a" * 40
    assert deployment_revision("ABCDEF1", revision) == "abcdef1"
    assert deployment_revision("feature-branch", revision) == "a" * 40


@pytest.mark.parametrize(
    ("response", "error"),
    [
        ((b"current-runner", 14500), None),
        ((None, -2), "missing or stale"),
        ((b"current-runner", 0), "missing or stale"),
        ((b"current-runner", -1), "missing or stale"),
        ((b"old-runner", 14900), "missing or stale"),
        (RedisError("private connection details"), "could not be read"),
    ],
)
def test_enabled_health_checks_only_the_current_expiring_lease(
    tmp_path, monkeypatch, response, error
):
    marker = tmp_path / "ready"
    marker.write_text("current-runner")
    monkeypatch.setattr(qa_runtime, "READY_FILE", marker)
    monkeypatch.setenv("QA_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://example.test/0?socket_timeout=50")
    client = MagicMock()
    client.__enter__.return_value = client
    probe = client.pipeline.return_value.__enter__.return_value
    probe.get.return_value.pttl.return_value.execute.side_effect = (
        response if isinstance(response, Exception) else lambda: response
    )
    from_url = MagicMock(return_value=client)
    monkeypatch.setattr(Redis, "from_url", from_url)
    subprocess_run = MagicMock(side_effect=AssertionError("Health spawned a subprocess"))
    monkeypatch.setattr(subprocess, "run", subprocess_run)

    if error:
        with pytest.raises(SystemExit, match=error):
            qa_runtime.health()
    else:
        qa_runtime.health()
    probe.get.assert_called_once_with(qa_runtime.HEARTBEAT)
    probe.get.return_value.pttl.assert_called_once_with(qa_runtime.HEARTBEAT)
    client.connection_pool.connection_kwargs.update.assert_called_once_with(
        socket_timeout=1, socket_connect_timeout=1, retry_on_timeout=False, decode_responses=False
    )
    assert from_url.call_args.kwargs["retry"].get_retries() == 0
    subprocess_run.assert_not_called()


def test_disabled_and_incomplete_startup_do_not_contact_redis(tmp_path, monkeypatch):
    monkeypatch.setattr(qa_runtime, "READY_FILE", tmp_path / "ready")
    from_url = MagicMock(side_effect=AssertionError("Redis must not be opened"))
    monkeypatch.setattr(Redis, "from_url", from_url)
    monkeypatch.setenv("QA_ENABLED", "false")
    qa_runtime.health()
    monkeypatch.setenv("QA_ENABLED", "true")
    with pytest.raises(SystemExit, match="startup is incomplete"):
        qa_runtime.health()
    from_url.assert_not_called()


def test_cli_probe_has_a_whole_process_deadline():
    # Simulate a probe that never returns, independently of Redis socket timeout handling.
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import pathlib, sys, time; "
                "from app import qa_runtime; "
                "from unittest.mock import patch; "
                "sys.argv = ['qa_runtime', 'health']; "
                "with_code = compile(pathlib.Path(qa_runtime.__file__).read_text(), qa_runtime.__file__, 'exec'); "
                "patch.object(pathlib.Path, 'read_text', side_effect=lambda *a, **k: time.sleep(20)).start(); "
                "exec(with_code, {'__name__': '__main__'})"
            ),
        ],
        env={**os.environ, "QA_ENABLED": "true"},
        capture_output=True,
        text=True,
        timeout=8,
        check=False,
    )
    assert result.returncode == 1
    assert "health probe timed out" in result.stderr
