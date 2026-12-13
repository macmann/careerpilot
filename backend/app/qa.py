"""Administrator QA orchestration using a dedicated PostgreSQL queue."""

import html
import json
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy.exc import IntegrityError

from app.candidate_schemas import Strict
from app.db import audit, config, now, redis
from app.qa_models import expires_at, qa_runs
from app.qa_runtime import deployment_revision
from app.security import DB, PlatformAdmin

router = APIRouter(prefix="/admin/qa")
HEARTBEAT = "careerpilot:qa:runner"
ACTIVE = ("queued", "preparing", "running", "cancelling")
# Stable IDs double as artifact filenames. Titles and report evidence are controlled strings.
SCENARIOS = {
    "signin": ("authentication", "Sign-in form and signed-out route protection"),
    "session": ("authentication", "Temporary password change, sign-out and session revocation"),
    "roles": ("authorization", "Candidate denied access to administrator QA"),
    "csrf": ("authorization", "Authenticated profile update requires CSRF"),
    "profile": ("candidate", "Profile update persists across requests"),
    "mobile": ("interface", "Mobile navigation and dark theme"),
    "health": ("operations", "Deployed application readiness"),
    "discovery": ("jobs", "Synthetic vacancy import, deduplication and search"),
    "analytics": ("analytics", "Real and fixture analytics cohorts"),
    "integrations": ("integrations", "Authorized live providers and notifications"),
    "applications": ("applications", "Document generation, review and submission"),
    "operations": ("operations", "Scheduler and diagnostic execution"),
    "assessment-policy": ("jobs", "Assessment consent and batch-size boundaries"),
    "cv-validation": ("candidate", "Master CV upload rejects missing file"),
    "candidate-documents": (
        "candidate",
        "Supporting uploads validate type, ownership and duplicates",
    ),
    "worker-status": ("operations", "Worker heartbeat through authenticated status"),
    "assessment": ("jobs", "Assessment, mandatory language and usage limits"),
}
SMOKE = ("signin", "health", "roles")


class RunRequest(Strict):
    mode: str = Field(pattern="^(full|smoke|selected)$")
    modules: list[str] = Field(default_factory=list, max_length=16)
    retention_days: int = Field(default=14, ge=1, le=90)
    telegram: bool = False
    ai_analysis: bool = False


def target():
    return config.qa_target_origin or config.app_base_url


def guard(db, actor):
    if db.scalar(sa.select(sa.exists().where(qa_runs.c.test_workspace_id == actor.workspace_id))):
        raise HTTPException(403, "QA test workspaces cannot access the QA center")


def owned_run(db, actor, identifier, *, lock=False):
    guard(db, actor)
    query = sa.select(qa_runs).where(
        qa_runs.c.id == identifier,
        qa_runs.c.workspace_id == actor.workspace_id,
        sa.or_(qa_runs.c.finished_at.is_(None), expires_at() > now()),
    )
    row = db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "QA run not found")
    return row


def public(row):
    return {
        key: value
        for key, value in row.items()
        if key not in {"test_workspace_id", "user_id", "workspace_id", "telegram"}
    }


@router.get("")
def overview(actor: PlatformAdmin, db: DB):
    guard(db, actor)
    online = bool(redis.exists(HEARTBEAT)) if config.qa_enabled else False
    rows = db.execute(
        sa.select(qa_runs)
        .where(
            qa_runs.c.workspace_id == actor.workspace_id,
            sa.or_(qa_runs.c.finished_at.is_(None), expires_at() > now()),
        )
        .order_by(qa_runs.c.created_at.desc())
        .limit(30)
    ).mappings()
    runs = [public(row) for row in rows]
    return {
        "enabled": config.qa_enabled,
        "online": online,
        "origin": target(),
        "modules": sorted({module for module, _ in SCENARIOS.values()}),
        "runs": runs,
        "notifications": [row["id"] for row in runs if row["finished_at"]],
    }


@router.post("/runs", status_code=202)
def start(data: RunRequest, request: Request, actor: PlatformAdmin, db: DB):
    guard(db, actor)
    if not config.qa_enabled or not redis.exists(HEARTBEAT):
        raise HTTPException(503, "QA runner is unavailable")
    if target() != config.app_base_url or not target().startswith("https://"):
        raise HTTPException(409, "QA target must match the configured HTTPS application origin")
    modules = {module for module, _ in SCENARIOS.values()}
    if data.mode == "selected" and (not data.modules or not set(data.modules) <= modules):
        raise HTTPException(422, "Select supported QA modules")
    results = [
        {"id": key, "module": module, "title": title, "status": "PENDING"}
        for key, (module, title) in SCENARIOS.items()
        if data.mode == "full"
        or (data.mode == "smoke" and key in SMOKE)
        or (data.mode == "selected" and module in data.modules)
    ]
    try:
        with db.begin_nested():
            row = (
                db.execute(
                    qa_runs.insert()
                    .values(
                        workspace_id=actor.workspace_id,
                        user_id=actor.user_id,
                        status="queued",
                        mode=data.mode,
                        origin=target(),
                        revision=deployment_revision(config.deployed_revision),
                        retention_days=data.retention_days,
                        telegram=data.telegram,
                        ai_requested=data.ai_analysis,
                        results=results,
                    )
                    .returning(qa_runs)
                )
                .mappings()
                .one()
            )
    except IntegrityError as error:
        raise HTTPException(409, "A QA run is already active") from error
    audit(db, request.state.correlation, "qa.queued", "qa_run", actor, row.id)
    return public(row)


@router.post("/runs/{identifier}/cancel")
def cancel(identifier: UUID, request: Request, actor: PlatformAdmin, db: DB):
    row = owned_run(db, actor, identifier, lock=True)
    if row.status not in ACTIVE:
        raise HTTPException(409, "QA run has already ended")
    db.execute(qa_runs.update().where(qa_runs.c.id == identifier).values(status="cancelling"))
    audit(db, request.state.correlation, "qa.cancel_requested", "qa_run", actor, identifier)
    return {"status": "cancelling"}


def report_markdown(row):
    counts = {
        status: sum(item["status"] == status for item in row.results)
        for status in ("PASS", "FAIL", "BLOCKED", "SKIPPED", "NOT RUN")
    }
    executed = counts["PASS"] + counts["FAIL"]
    lines = [
        f"# JobRovo QA run {row.id}",
        "",
        f"- Outcome: {row.status}",
        f"- Run detail: {row.outcome_detail or 'None'}",
        f"- Target: {row.origin}",
        f"- Revision: {row.revision}",
        f"- Started: {row.started_at}",
        f"- Finished: {row.finished_at}",
        f"- Total: {len(row.results)}",
        f"- Pass rate: {counts['PASS'] / executed:.1%}" if executed else "- Pass rate: unavailable",
        "- Counts: " + ", ".join(f"{key} {count}" for key, count in counts.items()),
        "",
    ]
    if row.diagnostics:
        for key, label in (
            ("exit_code", "Subprocess exit code"),
            ("failure_stage", "Failure stage"),
            ("runtime_error", "Runtime diagnostic"),
        ):
            if key in row.diagnostics:
                lines.append(f"- {label}: {row.diagnostics[key]}")
        lines.append("")
    for item in row.results:
        lines.extend([f"## {item['module']} · {item['title']}", "", f"- Result: {item['status']}"])
        for key, label in (
            ("severity", "Severity"),
            ("detail", "Actual"),
            ("expected", "Expected"),
            ("reproduce", "Reproduce"),
            ("duration_ms", "Duration (ms)"),
            ("console_errors", "Console error count"),
            ("failed_requests", "Failed request count"),
            ("runner_peak_rss_kib", "Python runner peak RSS (KiB)"),
        ):
            if key in item:
                lines.append(f"- {label}: {item[key]}")
        lines.append("")
    if row.analysis:
        lines.extend(["## Optional AI suggestions", "", "Review as untrusted model output.", ""])
        for key in ("status", "detail", "severity", "root_cause", "remediation"):
            if key in row.analysis:
                for line in str(row.analysis[key]).splitlines():
                    lines.append(f"> {key}: {line}")
    return "\n".join(lines)


@router.get("/runs/{identifier}/report/{kind}")
def report(identifier: UUID, kind: str, actor: PlatformAdmin, db: DB):
    row = owned_run(db, actor, identifier)
    headers = {
        "Content-Disposition": f'attachment; filename="jobrovo-qa-{identifier}.{kind}"',
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    markdown = report_markdown(row)
    if kind == "json":
        return Response(
            json.dumps(public(row), default=str), media_type="application/json", headers=headers
        )
    if kind == "html":
        return Response(
            f"<!doctype html><meta charset=utf-8><title>JobRovo QA</title><pre>{html.escape(markdown)}</pre>",
            media_type="text/html",
            headers=headers,
        )
    if kind == "md":
        return Response(markdown, media_type="text/markdown", headers=headers)
    raise HTTPException(404, "Unknown report format")


@router.get("/runs/{identifier}/evidence/{scenario}")
def evidence(identifier: UUID, scenario: str, actor: PlatformAdmin, db: DB):
    row = owned_run(db, actor, identifier)
    if (
        scenario not in SCENARIOS
        or not any(
            item["id"] == scenario and item.get("screenshot") is True for item in row.results
        )
        or not row.finished_at
        or row.finished_at + timedelta(days=row.retention_days) <= now()
    ):
        raise HTTPException(404, "QA evidence not found")
    path = Path(config.qa_artifact_root) / str(identifier) / f"{scenario}.png"
    if not path.is_file():
        raise HTTPException(404, "QA evidence not found")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})
