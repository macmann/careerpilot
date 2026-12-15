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
from app.qa_catalog import CHECKS, plan_checks, summarize
from app.qa_models import expires_at, qa_runs
from app.qa_runtime import HEARTBEAT, deployment_revision
from app.security import DB, PlatformAdmin

router = APIRouter(prefix="/admin/qa")
ACTIVE = ("queued", "preparing", "running", "cancelling")


class RunRequest(Strict):
    mode: str = Field(pattern="^(full|smoke|selected|regression)$")
    modules: list[str] = Field(default_factory=list, max_length=16)
    source_run: UUID | None = None
    scenarios: list[str] = Field(default_factory=list, max_length=40)
    retention_days: int = Field(default=14, ge=1, le=90)
    telegram: bool = False
    ai_analysis: bool = False


def target():
    return config.qa_target_origin or config.app_base_url


def guard(db, actor):
    if db.scalar(
        sa.select(
            sa.exists().where(
                sa.or_(
                    qa_runs.c.test_workspace_id == actor.workspace_id,
                    qa_runs.c.peer_workspace_id == actor.workspace_id,
                )
            )
        )
    ):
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


def remediation(results):
    groups = {}
    for item in results:
        if item["status"] == "FAIL":
            groups.setdefault(item["module"], []).append(
                {
                    "scenario": item["id"],
                    "classification": item.get("classification", "unclassified assertion"),
                    "expected": item.get("expected", item["title"]),
                    "actual": item.get("detail", "Review the scenario result."),
                    "reproduce": item.get("reproduce", "Repeat the failed scenario from this run."),
                }
            )
    return groups


def public(row):
    return {
        "summary": summarize(row.results),
        "remediation": remediation(row.results),
        **{
            key: value
            for key, value in row.items()
            if key
            not in {"test_workspace_id", "peer_workspace_id", "user_id", "workspace_id", "telegram"}
        },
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
        "modules": sorted({check.module for check in CHECKS.values()}),
        "revision": deployment_revision(config.deployed_revision),
        "prerequisites": sorted(
            {check.prerequisite for check in CHECKS.values() if check.prerequisite}
        ),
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
    modules = {check.module for check in CHECKS.values()}
    if data.mode == "selected" and (not data.modules or not set(data.modules) <= modules):
        raise HTTPException(422, "Select supported QA modules")
    failed = set()
    if data.mode == "regression":
        if not data.source_run:
            raise HTTPException(422, "Choose a completed QA run")
        source = owned_run(db, actor, data.source_run)
        if not source.finished_at:
            raise HTTPException(409, "Wait for the source run to finish")
        failed = {item["id"] for item in source.results if item["status"] == "FAIL"} & CHECKS.keys()
        if data.scenarios:
            if not set(data.scenarios) <= failed:
                raise HTTPException(422, "Select failed scenarios from the source run")
            failed = set(data.scenarios)
        if not failed:
            raise HTTPException(422, "The source run has no runnable failed scenarios")
    results = plan_checks(data.mode, modules=data.modules, ids=failed)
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
    summary = summarize(row.results)
    counts = summary["counts"]
    executed = summary["executed"]
    lines = [
        f"# JobRovo QA run {row.id}",
        "",
        f"- Outcome: {row.status}",
        f"- Run detail: {row.outcome_detail or 'None'}",
        f"- Target: {row.origin}",
        f"- Revision: {row.revision}",
        f"- Started: {row.started_at}",
        f"- Finished: {row.finished_at}",
        f"- Suite: {row.mode}",
        f"- Planned: {summary['planned']}",
        f"- Executed: {executed}",
        f"- Release ready: {summary['release_ready']}",
        f"- Execution coverage: {summary['execution_coverage']:.1%}"
        if row.results
        else "- Execution coverage: unavailable",
        f"- Pass rate: {counts['PASS'] / executed:.1%}" if executed else "- Pass rate: unavailable",
        "- Counts: " + ", ".join(f"{key} {count}" for key, count in counts.items()),
        "",
    ]
    lines.extend(["## Mandatory release gates", ""])
    lines.extend(f"- {name}: {status}" for name, status in summary["gates"].items())
    lines.append("")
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
            ("layer", "Environment"),
            ("classification", "Classification"),
            ("severity", "Severity"),
            ("screenshot", "Private screenshot available"),
            ("step", "Failed step"),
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
    groups = remediation(row.results)
    if groups:
        lines.extend(["## Codex remediation", ""])
        for module, failures in sorted(groups.items()):
            lines.extend([f"### {module}", ""])
            for item in failures:
                lines.append(
                    f"- {item['scenario']} ({item['classification']}). {item['reproduce']}"
                )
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
        scenario not in CHECKS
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
