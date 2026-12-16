"""Container-local readiness and bounded Redis heartbeat probes."""

import os
import signal
import sys
from pathlib import Path
from uuid import uuid4

WORKER_KEY = "careerpilot:worker"
SCHEDULER_KEY = "careerpilot:scheduler"
SERVICE_TTL = 35
SERVICE_MARKERS = {
    "worker": Path("/tmp/jobrovo-worker-ready"),
    "scheduler": Path("/tmp/jobrovo-scheduler-ready"),
}
PROBE_TIMEOUT = 4


def probe_settings():
    return {key.lower(): value for key, value in os.environ.items() if value}


def enabled(settings, key, default):
    value = settings.get(key, str(default)).lower()
    if value in {"0", "off", "f", "false", "n", "no"}:
        return False
    if value in {"1", "on", "t", "true", "y", "yes"}:
        return True
    sys.exit(f"Invalid {key.upper()} setting.")


def readiness_text(path, label):
    try:
        value = path.read_text().strip()
    except (OSError, UnicodeError):
        sys.exit(f"{label} startup is incomplete.")
    if not value:
        sys.exit(f"{label} startup is incomplete.")
    return value


def process_start(pid):
    # The comm field can contain spaces and closing parentheses.
    stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    if stat[0] in {"Z", "X"}:
        raise ValueError("Process has exited")
    return stat[19]


def mark_ready(service):
    pid = os.getpid()
    token = uuid4().hex
    SERVICE_MARKERS[service].write_text(f"{pid} {process_start(pid)} {token}")
    return token


def service_token(service):
    value = readiness_text(SERVICE_MARKERS[service], service)
    try:
        pid, started, token = value.split()
        if int(pid) <= 0 or process_start(int(pid)) != started:
            raise ValueError("Process generation mismatch")
    except (OSError, ValueError, IndexError):
        sys.exit(f"{service} startup is incomplete or its process has exited.")
    return token


def check_lease(settings, label, key, ttl_seconds, token):
    from redis import Redis
    from redis.backoff import NoBackoff
    from redis.exceptions import RedisError
    from redis.retry import Retry

    try:
        with Redis.from_url(
            settings.get("redis_url", ""),
            socket_timeout=1,
            socket_connect_timeout=1,
            retry=Retry(NoBackoff(), 0),
        ) as client:
            # redis-py lets URL query options override keyword values.
            client.connection_pool.connection_kwargs.update(
                socket_timeout=1,
                socket_connect_timeout=1,
                retry_on_timeout=False,
                decode_responses=False,
            )
            with client.pipeline() as probe:
                heartbeat, ttl = probe.get(key).pttl(key).execute()
    except (OSError, RedisError, ValueError):
        sys.exit(f"{label} heartbeat could not be read from Redis.")
    if heartbeat != token.encode() or not 0 < ttl <= ttl_seconds * 1000:
        sys.exit(f"{label} heartbeat is missing or stale.")


def health(service):
    settings = probe_settings()
    if service == "scheduler" and not enabled(settings, "scheduler_enabled", True):
        return
    key = WORKER_KEY if service == "worker" else SCHEDULER_KEY
    check_lease(settings, service, key, SERVICE_TTL, service_token(service))


def probe_timeout(*_):
    sys.exit("Service health probe timed out.")


def bounded(probe, *args):
    signal.signal(signal.SIGALRM, probe_timeout)
    signal.alarm(PROBE_TIMEOUT)
    try:
        probe(*args)
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in SERVICE_MARKERS:
        sys.exit("Choose worker or scheduler.")
    bounded(health, sys.argv[1])
