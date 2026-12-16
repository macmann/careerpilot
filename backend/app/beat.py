"""Run one Beat process per database using a session advisory lock."""

import signal
import subprocess
import sys
from threading import Event

from celery.beat import PersistentScheduler
from redis.exceptions import RedisError
from sqlalchemy import text

from app.db import config, engine, redis
from app.service_health import SCHEDULER_KEY, SERVICE_TTL, mark_ready


class HealthScheduler(PersistentScheduler):
    readiness_token = None

    def apply_async(self, entry, producer=None, advance=True, **kwargs):
        result = super().apply_async(entry, producer=producer, advance=advance, **kwargs)
        if entry.task == "careerpilot.dispatch":
            if self.readiness_token is None:
                self.readiness_token = mark_ready("scheduler")
            try:
                redis.set(SCHEDULER_KEY, self.readiness_token, ex=SERVICE_TTL)
            except RedisError:
                print("Scheduler heartbeat could not be published")
        return result


def main():
    if not config.scheduler_enabled:
        print("Scheduler disabled by configuration")
        stop = Event()
        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, lambda *_: stop.set())
        stop.wait()
        return 0
    with engine.connect() as connection:
        if not connection.scalar(text("select pg_try_advisory_lock(913781023)")):
            print("A scheduler already owns the database lease")
            return 1
        connection.commit()
        beat = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "app.operations",
                "beat",
                "--loglevel",
                config.log_level,
                "--scheduler",
                "app.beat:HealthScheduler",
                "--schedule",
                "/tmp/careerpilot-beat",
            ]
        )
        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, lambda *_: beat.terminate())
        try:
            while True:
                try:
                    return beat.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    connection.execute(text("select 1"))
                    connection.commit()
        finally:
            if beat.poll() is None:
                beat.terminate()
                beat.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
