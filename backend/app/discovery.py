"""Bounded discovery execution using the existing Celery and execution tables."""

from datetime import UTC, timedelta
from time import monotonic, sleep
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import HTTPException
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert

from app.candidate import candidate, configuration, hard_filter_gate, scope, snapshot
from app.candidate_schemas import Jobs
from app.db import audit, config, engine, now, redis
from app.job_adapters import FeedError, discover
from app.job_models import discovery_runs, queries, vacancies
from app.job_schemas import DiscoveryLimits, DiscoverySchedule, SearchQuery, Sources
from app.job_store import event, persist, query_matches, record
from app.logging_config import service_logger
from app.models import memberships, profiles, runs, schedules, users, workspaces
from app.operations import app

TASK = "job-discovery"
log = service_logger("discovery")
CONFIGS = {
    "job-sources": Sources,
    "discovery-limits": DiscoveryLimits,
    "discovery-schedule": DiscoverySchedule,
}


def settings_for(db, owner, domain):
    stored = snapshot(db, owner, domain)
    if stored:
        return CONFIGS[domain].model_validate(stored.value)
    if domain == "discovery-schedule":
        legacy = configuration(db, owner, "automation")
        return DiscoverySchedule(
            interval_minutes=min(legacy["frequency_minutes"] or 240, 1440),
            timezone=legacy["timezone"] or config.default_timezone,
            from_time=legacy["active_from"] or "00:00",
            until_time=legacy["active_until"] or "23:59",
            mode="daily" if legacy["schedule"] == "daily" else "interval",
        )
    return CONFIGS[domain]()


def next_discovery(schedule, after, *, initial=False):
    if not schedule.enabled:
        return None
    zone = ZoneInfo(schedule.timezone)
    after = after.astimezone(UTC)
    first = after + timedelta(minutes=0 if initial else schedule.interval_minutes)
    if schedule.mode == "daily":
        first = after
    cursor = first.replace(second=0, microsecond=0)
    if cursor <= after or cursor < first:
        cursor += timedelta(minutes=1)
    today = after.astimezone(zone).date()
    # Scan UTC so gaps, folds and overnight windows follow the configured local timezone.
    for _minute in range(60 * 72):
        local = cursor.astimezone(zone)
        clock = local.strftime("%H:%M")
        if schedule.from_time <= schedule.until_time:
            in_window = schedule.from_time <= clock <= schedule.until_time
        else:
            in_window = clock >= schedule.from_time or clock <= schedule.until_time
        if in_window and (schedule.mode == "interval" or initial or local.date() > today):
            return cursor
        cursor += timedelta(minutes=1)
    return None


def query_view(db, owner, query_id=None):
    query = sa.select(queries).where(scope(queries, owner), queries.c.archived_at.is_(None))
    if query_id:
        query = query.where(queries.c.id == query_id)
    return (
        db.execute(
            query.order_by(
                queries.c.value["priority"].as_integer().desc(),
                queries.c.created_at,
                queries.c.id,
            ).limit(100)
        )
        .mappings()
        .all()
    )


EMPLOYER_PROVIDERS = {"greenhouse", "lever", "personio"}


def enqueue(
    db,
    actor,
    owner,
    correlation,
    trigger="manual",
    query_id=None,
    target=None,
    external_id=None,
    source_kind=None,
):
    limits = settings_for(db, owner, "discovery-limits")
    from app.agent_policy import effective_agent_policy, get_agent, policy_limits

    day = now().replace(hour=0, minute=0, second=0, microsecond=0)
    cap = policy_limits(db)["daily_vacancies"]
    agent = get_agent(db, owner) if trigger not in {"manual", "recruitment"} else None
    if agent:
        cap = min(cap, effective_agent_policy(db, agent.policy).new_vacancy_limit)
    used = db.scalar(
        sa.select(
            sa.func.coalesce(
                sa.func.sum(discovery_runs.c.report["metrics"]["new_vacancies"].as_integer()),
                0,
            )
        ).where(scope(discovery_runs, owner), discovery_runs.c.created_at >= day)
    )
    if used >= cap:
        raise HTTPException(409, "The daily unique vacancy limit has been reached")
    limits = limits.model_copy(update={"max_new": min(limits.max_new, cap - used)})
    configured = settings_for(db, owner, "job-sources").boards
    boards = [
        board.model_dump(mode="json")
        for board in sorted(
            configured,
            key=lambda value: value.priority,
            reverse=True,
        )
        if board.enabled and board.authorized
    ]
    if target:
        boards = [
            board
            for board in boards
            if (
                board["adapter"] == target["adapter"]
                and board["account"].casefold() == target["account"]
                and board["region"] == target["region"]
            )
        ]
    from app.geography import locations
    from app.integration_store import active_integrations

    external = (
        active_integrations(db, owner, include_gmail=external_id is not None) if not target else []
    )
    if external_id:
        external = [item for item in external if item.id == external_id]
        boards = []
    if source_kind == "feeds":
        external = [row for row in external if row.provider in EMPLOYER_PROVIDERS]
    elif source_kind == "api":
        external = [row for row in external if row.provider not in EMPLOYER_PROVIDERS]
        boards = []
    external = external[: limits.max_sources]
    boards = boards[: max(0, limits.max_sources - len(external))]
    if not boards and not external and (target or {}).get("adapter") != "search":
        raise HTTPException(409, "Enable an authorized discovery integration or employer feed")
    saved = query_view(db, owner, query_id)
    if query_id and not saved:
        raise HTTPException(404, "Search query not found")
    selected = [row for row in saved if row.value["enabled"]][: limits.max_queries]
    if query_id and not selected:
        raise HTTPException(409, "Enable the search query before running it")
    policy = configuration(db, owner, "jobs")
    values = [row.value for row in selected]
    if target:
        values, selected = [], []
    if not values and not saved and not target:
        roles = list(dict.fromkeys(policy["roles"] + policy.get("alternative_roles", [])))
        values = [
            SearchQuery(keywords=role).model_dump(mode="json")
            for role in roles[: limits.max_queries]
        ]
    execution = db.scalar(
        insert(runs)
        .values(
            workspace_id=actor.workspace_id,
            user_id=actor.user_id,
            run_type=TASK,
            correlation_id=correlation,
            trigger_type=trigger,
            status="queued",
        )
        .on_conflict_do_nothing()
        .returning(runs.c.id)
    )
    if not execution:
        raise HTTPException(409, "A discovery run is already queued or running")
    source_version = snapshot(db, owner, "job-sources")
    db.execute(
        discovery_runs.insert().values(
            candidate_id=owner,
            execution_id=execution,
            configuration={
                "boards": boards,
                "limits": limits.model_dump(mode="json"),
                "queries": values,
                "query_ids": [str(row.id) for row in selected],
                "source_version": source_version.version if source_version else None,
                "external": [
                    {"id": str(item.id), "revision": item.revision, "provider": item.provider}
                    for item in external
                ],
                "geography": locations(db, owner).model_dump(mode="json"),
                "target": target,
                "preferences": {
                    key: policy[key] for key in ("max_posting_age_hours", "rules", "unknown_filter")
                },
            },
            report={"status": "queued", "sources": {}, "metrics": {}, "ai_calls": 0},
        )
    )
    audit(db, correlation, "discovery.queued", "execution", actor, execution)
    return execution


def publish(execution):
    try:
        process.apply_async(args=[str(execution)], retry=False)
        return True
    except (OperationalError, RedisError, OSError):
        return False


def dispatch_due():
    current = now()
    with engine.begin() as db:
        due = (
            db.execute(
                sa.select(schedules)
                .join(
                    users,
                    users.c.id == schedules.c.user_id,
                )
                .join(workspaces, workspaces.c.id == schedules.c.workspace_id)
                .where(
                    schedules.c.task_type == TASK,
                    schedules.c.enabled,
                    schedules.c.next_execution_at <= current,
                    users.c.status == "active",
                    ~users.c.must_change_password,
                    workspaces.c.status == "active",
                )
                .order_by(schedules.c.next_execution_at)
                .limit(30)
                .with_for_update(of=schedules, skip_locked=True)
            )
            .mappings()
            .all()
        )
        for row in due:
            owner = candidate(db, row)
            from app.agent_policy import get_agent

            if not owner or get_agent(db, owner):
                continue
            schedule = settings_for(db, owner, "discovery-schedule")
            if schedule.enabled:
                # A due interval which passed during downtime still respects active hours.
                clock = current.astimezone(ZoneInfo(schedule.timezone)).strftime("%H:%M")
                allowed = (
                    schedule.from_time <= clock <= schedule.until_time
                    if schedule.from_time <= schedule.until_time
                    else clock >= schedule.from_time or clock <= schedule.until_time
                )
                if allowed:
                    try:
                        enqueue(db, row, owner, uuid4(), trigger="scheduled")
                    except HTTPException:
                        pass
            db.execute(
                schedules.update()
                .where(schedules.c.id == row.id)
                .values(
                    next_execution_at=next_discovery(schedule, current),
                    updated_at=current,
                )
            )


def outbox():
    with engine.begin() as db:
        queued = db.scalars(
            sa.select(runs.c.id)
            .where(
                runs.c.run_type == TASK,
                runs.c.status == "queued",
            )
            .order_by(runs.c.created_at)
            .limit(50)
        ).all()
    for execution in queued:
        publish(execution)


def report_update(db, execution, report):
    db.execute(
        discovery_runs.update()
        .where(
            discovery_runs.c.execution_id == execution,
        )
        .values(report=report)
    )


def is_running(db, execution):
    return (
        db.scalar(
            sa.select(discovery_runs.c.cancelled_at).where(
                discovery_runs.c.execution_id == execution,
            )
        )
        is None
    )


def finish(db, run, report, started):
    db.execute(sa.select(runs.c.id).where(runs.c.id == run.id).with_for_update())
    cancelled = not is_running(db, run.id)
    report["duration_ms"] = round((monotonic() - started) * 1000)
    if cancelled:
        report["status"] = "cancelled"
    report_update(db, run.id, report)
    success = report["status"] in {"completed", "partially_completed", "cancelled"}
    changed = db.scalar(
        runs.update()
        .where(
            runs.c.id == run.id,
            runs.c.status == "running",
        )
        .values(
            status="succeeded" if success else "failed",
            completed_at=now(),
            result={"discovery_status": report["status"], **report["metrics"]},
            error_summary=report.get("error"),
        )
        .returning(runs.c.id)
    )
    if changed:
        audit(db, run.correlation_id, f"discovery.{report['status']}", "execution", run, run.id)
        log.info(
            "discovery.finished",
            extra={
                "execution_id": run.id,
                "correlation_id": run.correlation_id,
                "stage": report["status"],
                "duration_ms": report["duration_ms"],
            },
        )


def eligible_owner(db, run):
    owner = db.scalar(
        sa.select(profiles.c.id)
        .join(
            users,
            profiles.c.owner_user_id == users.c.id,
        )
        .join(workspaces, profiles.c.workspace_id == workspaces.c.id)
        .join(
            memberships,
            sa.and_(
                memberships.c.user_id == users.c.id, memberships.c.workspace_id == workspaces.c.id
            ),
        )
        .where(
            profiles.c.workspace_id == run.workspace_id,
            profiles.c.owner_user_id == run.user_id,
            users.c.status == "active",
            ~users.c.must_change_password,
            workspaces.c.status == "active",
        )
        .with_for_update(of=profiles)
    )

    if owner and run.trigger_type not in {"manual", "recruitment"}:
        from app.agent_policy import get_agent, permits

        if get_agent(db, owner) and not permits(db, owner, "discovery"):
            return None
    return owner


def store_filter_decision(db, owner, posting, result, preferences, execution):
    job_id = UUID(result["job_id"])
    row = record(db, owner, job_id)
    if row.state in {"applied", "skipped_manual", "requires_review"}:
        return
    fields = (
        "title",
        "country",
        "city",
        "location",
        "employer",
        "employment_type",
        "work_arrangement",
    )
    attributes = {field: {value} for field in fields if (value := getattr(posting, field))}
    decision = hard_filter_gate(attributes, preferences)
    reason = (
        "Vacancy does not satisfy a configured hard filter"
        if decision == "fail"
        else "A mandatory or excluded preference could not be evaluated"
        if decision == "review"
        else None
    )
    if reason:
        state = "skipped_preference" if decision == "fail" else "preference_review"
        if row.decision.get("preference_decision") != decision:
            event(db, owner, job_id, state, {"reason": reason}, execution)
        result["pending_assessment"] = 0
        result[state] = 1
        db.execute(
            vacancies.update()
            .where(vacancies.c.id == job_id)
            .values(
                state=state,
                decision={**row.decision, "reason": reason, "preference_decision": decision},
            )
        )
    elif row.decision.get("preference_decision"):
        db.execute(
            vacancies.update()
            .where(vacancies.c.id == job_id)
            .values(
                decision={**row.decision, "reason": None, "preference_decision": None},
            )
        )


def run_sources(run, job, report, started):
    from app.agent_policy import policy_limits
    from app.job_schemas import Board

    limits = DiscoveryLimits.model_validate(job.configuration["limits"])
    with engine.begin() as db:
        day = now().replace(hour=0, minute=0, second=0, microsecond=0)
        used = db.scalar(
            sa.select(
                sa.func.coalesce(
                    sa.func.sum(discovery_runs.c.report["metrics"]["new_vacancies"].as_integer()),
                    0,
                )
            ).where(
                scope(discovery_runs, job.candidate_id),
                discovery_runs.c.created_at >= day,
                discovery_runs.c.execution_id != run.id,
            )
        )
        cap = policy_limits(db)["daily_vacancies"] - used
    if cap <= 0:
        report["status"] = "limited"
        report["error"] = "The platform daily vacancy limit has been reached"
        return report
    limits = limits.model_copy(update={"max_new": min(limits.max_new, cap)})
    deadline = started + limits.duration_seconds
    target = job.configuration.get("target") or {}
    if target.get("adapter") == "search":
        from app.search_worker import process

        return process(run, job, report, target, limits, deadline)
    selected_queries = [SearchQuery.model_validate(item) for item in job.configuration["queries"]]
    preferences = Jobs.model_validate(job.configuration["preferences"])
    request_count = 0
    completed = 0
    for value in job.configuration["boards"]:
        board = Board.model_validate(value)
        label = f"{board.adapter}:{board.region}:{board.account.casefold()}"
        metrics = {"requests": 0}
        report["sources"][label] = metrics
        with engine.begin() as db:
            if not is_running(db, run.id):
                break
            configured = settings_for(db, job.candidate_id, "job-sources").boards
            if board not in configured or not eligible_owner(db, run):
                metrics.update(status="failed", error="Feed authorization changed")
                continue
        if selected_queries and all(
            q.adapter not in {None, board.adapter} for q in selected_queries
        ):
            metrics["status"] = "skipped"
            continue
        if request_count >= limits.max_requests or monotonic() >= deadline:
            metrics.update(status="limited", error="Discovery execution limit reached")
            continue
        cooldown = f"careerpilot:discovery:{job.candidate_id}:{label}"
        if limits.cooldown_seconds and not redis.set(
            cooldown, "1", nx=True, ex=limits.cooldown_seconds
        ):
            metrics.update(status="limited", error="Source is cooling down")
            continue
        postings = []
        for attempt in range(limits.retries + 1):
            remaining = deadline - monotonic()
            if remaining <= 1 or request_count >= limits.max_requests:
                metrics.update(status="limited", error="Discovery execution limit reached")
                break
            try:
                request_count += 1
                metrics["requests"] += 1
                if board.adapter == "careers":
                    from app.vacancy_reader import offline_reader, read

                    with engine.begin() as db:
                        permission = configuration(db, job.candidate_id, "adaptive-browser")[
                            "browser_enabled"
                        ]
                    postings, malformed, encountered = read(
                        board,
                        min(remaining, limits.timeout_seconds),
                        limits.max_response_kb * 1024,
                        offline_reader(run, job.candidate_id)
                        if permission and remaining > 30
                        else None,
                    )
                else:
                    postings, malformed, encountered = discover(
                        board,
                        min(remaining, limits.timeout_seconds),
                        limits.max_response_kb * 1024,
                        limits.max_listings_per_source,
                    )
                metrics.update(
                    status="completed",
                    encountered=encountered,
                    malformed=malformed,
                    limited_listings=max(0, encountered - limits.max_listings_per_source),
                )
                completed += 1
                break
            except FeedError as error:
                metrics.update(status="failed", error=str(error))
                if attempt < limits.retries and monotonic() + 2**attempt < deadline:
                    sleep(2**attempt)
        if metrics["status"] == "completed":
            metrics.pop("error", None)
        from app.enrichment import select_postings, targets

        target = job.configuration.get("target")
        bindings = {}

        if target:
            collected = []
            for item in target.get("batch", [target]):
                rows = select_postings(
                    item,
                    postings,
                    not metrics.get("limited_listings") and not metrics.get("malformed"),
                )
                for posting in rows:
                    bindings.setdefault(id(posting), []).append(item)
                    collected.append(posting)
            postings = [p for p in collected if len(bindings[id(p)]) == 1]
            if not postings and metrics["status"] == "completed":
                metrics["message"] = "The vacancy was not present in the retrieved feed sample"
                metrics["target_missing"] = 1
        for posting in postings:
            if monotonic() >= deadline:
                metrics["status"] = "limited"
                break
            if not target and not query_matches(
                posting, selected_queries, job.configuration["preferences"]
            ):
                metrics["filtered"] = metrics.get("filtered", 0) + 1
                continue
            with engine.begin() as db:
                if not is_running(db, run.id):
                    break
                owner = eligible_owner(db, run)
                if owner != job.candidate_id:
                    raise FeedError("Candidate account is unavailable")
                binding = bindings[id(posting)][0] if target else {}
                identifier = UUID(binding["job"]) if binding.get("job") else None
                if identifier and targets(db, owner, [identifier]).get(identifier) != binding:
                    continue
                result = persist(
                    db,
                    owner,
                    posting,
                    "feed",
                    run.id,
                    enrichment_id=identifier,
                    allow_new=report["metrics"].get("new_vacancies", 0) < limits.max_new,
                )
                if not target and "job_id" in result:
                    store_filter_decision(db, owner, posting, result, preferences, run.id)
                for key, amount in result.items():
                    if type(amount) is int:
                        metrics[key] = metrics.get(key, 0) + amount
                        report["metrics"][key] = report["metrics"].get(key, 0) + amount
                report_update(db, run.id, report)
        with engine.begin() as db:
            report_update(db, run.id, report)
    from app.external_discovery import run_external

    request_count, external_completed = run_external(
        run, job, report, deadline, limits, request_count
    )
    completed += external_completed
    report["metrics"]["outbound_requests"] = request_count
    failures = any(item["status"] in {"failed", "limited"} for item in report["sources"].values())
    report["status"] = (
        ("partially_completed" if completed else "failed") if failures else "completed"
    )
    if failures and not completed:
        report["error"] = "No requested feed completed"


@app.task(name="careerpilot.discover_jobs", soft_time_limit=165, time_limit=175)
def process(execution):
    execution = UUID(execution)
    started = monotonic()
    with engine.begin() as db:
        run = (
            db.execute(
                runs.update()
                .where(
                    runs.c.id == execution,
                    runs.c.run_type == TASK,
                    runs.c.status == "queued",
                )
                .values(status="running", started_at=now())
                .returning(runs)
            )
            .mappings()
            .one_or_none()
        )
        if not run:
            return
        job = (
            db.execute(
                sa.select(discovery_runs).where(
                    discovery_runs.c.execution_id == execution,
                )
            )
            .mappings()
            .one()
        )
        report = {**job.report, "status": "running"}
        report_update(db, execution, report)
        if job.configuration["query_ids"]:
            db.execute(
                queries.update()
                .where(
                    scope(queries, job.candidate_id),
                    queries.c.id.in_([UUID(value) for value in job.configuration["query_ids"]]),
                )
                .values(last_run_at=now())
            )
    log.info(
        "discovery.started",
        extra={
            "execution_id": run.id,
            "correlation_id": run.correlation_id,
            "operation": run.run_type,
        },
    )
    from app.agent_policy import get_agent, permits

    with engine.connect() as db:
        managed = get_agent(db, job.candidate_id)
        permitted = (
            not managed
            or run.trigger_type in {"manual", "recruitment"}
            or permits(db, job.candidate_id, "discovery")
        )
    if not permitted:
        report.update(status="failed", error="Candidate agent processing is paused")
        with engine.begin() as db:
            finish(db, run, report, started)
        return
    try:
        run_sources(run, job, report, started)
    except Exception as error:  # noqa: BLE001
        log.warning(
            "discovery.failed",
            extra={
                "execution_id": execution,
                "error_category": type(error).__name__,
            },
        )
        report.update(
            status="partially_completed" if report["metrics"] else "failed",
            error="Discovery stopped before completing every source",
        )
    with engine.begin() as db:
        finish(db, run, report, started)

    if run.trigger_type != "recruitment" and report["status"] in {
        "completed",
        "partially_completed",
    }:
        from app.assessment_worker import auto_handoff

        auto_handoff(execution, run, job.candidate_id)
