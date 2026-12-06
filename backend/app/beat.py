"""Run one Beat process per database using a session advisory lock."""

import signal
import subprocess
import sys
from threading import Event

from sqlalchemy import text

from app.db import config, engine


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
