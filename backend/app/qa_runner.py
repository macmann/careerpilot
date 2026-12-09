"""Single-node QA supervisor. Browser work runs in a bounded child process."""

import os
import secrets
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy as sa

from app.db import config, engine, now, redis
from app.models import memberships, sessions, users, workspaces
from app.qa import ACTIVE, HEARTBEAT, target
from app.qa_models import expires_at, qa_runs
from app.security import hasher

ROOT = Path(config.qa_artifact_root)
STOP = False
LOCK = 119134053


def stop(*_):
    global STOP
    STOP = True


def update(db, identifier, **values):
    db.execute(qa_runs.update().where(qa_runs.c.id == identifier).values(**values))


def email_for(identifier, role):
    return f"qa-{identifier.hex}-{role}@example.com"


def finish(db, row, state, detail=None):
    if row.test_workspace_id:
        workspace = row.test_workspace_id
        db.execute(
            workspaces.update().where(workspaces.c.id == workspace).values(status="disabled")
        )
        db.execute(sessions.delete().where(sessions.c.workspace_id == workspace))
        db.execute(
            users.update()
            .where(
                users.c.id.in_(
                    sa.select(memberships.c.user_id).where(memberships.c.workspace_id == workspace)
                ),
                users.c.email.in_([email_for(row.id, role) for role in ("admin", "user")]),
            )
            .values(status="disabled")
        )
    results = [
        dict(item, status="NOT RUN") if item["status"] in {"PENDING", "RUNNING"} else item
        for item in row.results
    ]
    if state == "completed" and any(item["status"] == "FAIL" for item in results):
        state = "failed"
    finished = now()
    update(db, row.id, status=state, results=results, finished_at=finished, outcome_detail=detail)
    if row.telegram:
        from app.candidate import candidate
        from app.telegram_delivery import enqueue

        owner = candidate(db, row)
        if owner:
            counts = ", ".join(
                f"{sum(item['status'] == status for item in results)} {status}"
                for status in ("PASS", "FAIL", "BLOCKED", "NOT RUN")
            )
            elapsed = round((finished - (row.started_at or row.created_at)).total_seconds())
            enqueue(
                db,
                owner,
                f"qa:{row.id}",
                "qa",
                f"JobRovo QA {row.id} {state} ({elapsed}s). {counts}. {row.origin}/administration#qa",
            )


def cleanup_expired(db):
    expired = db.scalars(sa.select(qa_runs.c.id).where(expires_at() <= now()).limit(50))
    for identifier in expired:
        try:
            shutil.rmtree(ROOT / str(identifier))
        except FileNotFoundError:
            pass
        except OSError:
            continue
        db.execute(qa_runs.delete().where(qa_runs.c.id == identifier))


def select_run(db, identifier):
    return (
        db.execute(sa.select(qa_runs).where(qa_runs.c.id == identifier).with_for_update())
        .mappings()
        .one()
    )


def supervise(run):
    started = time.monotonic()
    process = subprocess.Popen(
        [sys.executable, "-m", "app.qa_runner", str(run.id)],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    state = "interrupted"
    detail = "The runner stopped before the suite finished."
    try:
        while not STOP:
            redis.set(HEARTBEAT, "1", ex=15)
            with engine.begin() as db:
                row = select_run(db, run.id)
                update(db, row.id, heartbeat=now())
            if row.status == "cancelling":
                state = "cancelled"
                break
            if time.monotonic() - started >= config.qa_timeout_seconds:
                state = "failed"
                detail = "The configured QA run timeout elapsed."
                break
            if process.poll() is not None:
                state = "completed" if process.returncode == 0 else "failed"
                detail = (
                    None
                    if process.returncode == 0
                    else "The Chromium scenario process exited unexpectedly."
                )
                break
            time.sleep(2)
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
        with engine.begin() as db:
            row = select_run(db, run.id)
            if row.status == "cancelling":
                finish(db, row, "cancelled")
            else:
                finish(db, row, state, detail)


def run_forever():
    if not config.qa_enabled:
        while not STOP:
            time.sleep(2)
        return
    from playwright.sync_api import sync_playwright  # noqa: F401

    if not Path("/usr/bin/chromium").is_file() or not os.access(ROOT, os.W_OK):
        raise SystemExit("QA Chromium or artifact storage unavailable")
    if target() != config.app_base_url or not target().startswith("https://"):
        raise SystemExit("QA requires the configured HTTPS application origin")
    with engine.connect() as lease:
        if not lease.scalar(sa.select(sa.func.pg_try_advisory_lock(LOCK))):
            raise SystemExit("QA runner is already active")
        lease.commit()
        with engine.begin() as db:
            abandoned = list(
                db.execute(
                    sa.select(qa_runs)
                    .where(qa_runs.c.status.in_(("preparing", "running", "cancelling")))
                    .with_for_update()
                ).mappings()
            )
            for row in abandoned:
                if row.status == "cancelling":
                    finish(db, row, "cancelled")
                else:
                    finish(db, row, "interrupted", "Recovered after a runner restart.")
        try:
            while not STOP:
                # Detect a lost advisory-lock connection before accepting another run.
                lease.execute(sa.select(1))
                lease.commit()
                redis.set(HEARTBEAT, "1", ex=15)
                with engine.begin() as db:
                    cleanup_expired(db)
                    row = (
                        db.execute(
                            sa.select(qa_runs).where(qa_runs.c.status.in_(ACTIVE)).with_for_update()
                        )
                        .mappings()
                        .first()
                    )
                    if row and row.status == "queued":
                        update(db, row.id, status="preparing", started_at=now(), heartbeat=now())
                    elif row and row.status == "cancelling":
                        finish(db, row, "cancelled")
                        row = None
                if row and row.status == "queued":
                    supervise(row)
                else:
                    time.sleep(2)
        finally:
            redis.delete(HEARTBEAT)


def provision(identifier):
    passwords = {role: secrets.token_urlsafe(32) for role in ("admin", "user")}
    workspace = uuid4()
    with engine.begin() as db:
        row = select_run(db, identifier)
        if row.status != "preparing" or row.origin != target():
            return None
        db.execute(
            workspaces.insert().values(id=workspace, name=f"QA {identifier}", status="active")
        )
        update(db, identifier, test_workspace_id=workspace, status="running")
        accounts = {}
        for role, password in passwords.items():
            email = email_for(identifier, role)
            user = db.scalar(
                users.insert()
                .values(
                    email=email,
                    display_name=f"QA {role}",
                    password_hash=hasher.hash(password),
                    status="active",
                    must_change_password=role == "admin",
                )
                .returning(users.c.id)
            )
            db.execute(memberships.insert().values(workspace_id=workspace, user_id=user, role=role))
            accounts[role] = (email, password)
    return row, accounts


def child(identifier):
    from app.qa_scenarios import execute

    provisioned = provision(identifier)
    if provisioned:
        row, accounts = provisioned
        execute(row, accounts, ROOT, select_run, update)
        if row.ai_requested:
            from app.qa_analysis import analyze

            analyze(identifier)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        child(UUID(sys.argv[1]))
    else:
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        run_forever()
