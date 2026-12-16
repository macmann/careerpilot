from unittest.mock import MagicMock

import pytest

from app import service_health as health


@pytest.mark.parametrize(
    "service,key", [("worker", health.WORKER_KEY), ("scheduler", health.SCHEDULER_KEY)]
)
def test_running_generation_checks_service_lease(service, key, monkeypatch, tmp_path):
    monkeypatch.setitem(health.SERVICE_MARKERS, service, tmp_path / "ready")
    check = MagicMock()
    monkeypatch.setattr(health, "check_lease", check)
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    with pytest.raises(SystemExit, match="startup is incomplete"):
        health.health(service)
    first = health.mark_ready(service)
    health.health(service)
    assert check.call_args.args[1:] == (service, key, 35, first)
    second = health.mark_ready(service)
    health.health(service)
    assert second != first and check.call_args.args[-1] == second
    monkeypatch.setattr(health, "process_start", MagicMock(return_value="replacement"))
    with pytest.raises(SystemExit, match="process has exited"):
        health.health(service)


def test_disabled_scheduler_ignores_redis(monkeypatch):
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    check = MagicMock(side_effect=AssertionError("Redis must not be used"))
    monkeypatch.setattr(health, "check_lease", check)
    health.health("scheduler")
    check.assert_not_called()


def test_service_markers_do_not_accept_exited_process(monkeypatch, tmp_path):
    marker = tmp_path / "ready"
    marker.write_text("999999999 1 old-token")
    monkeypatch.setitem(health.SERVICE_MARKERS, "worker", marker)
    with pytest.raises(SystemExit, match="process has exited"):
        health.health("worker")
