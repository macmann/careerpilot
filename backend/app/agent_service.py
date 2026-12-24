"""Advance candidate workflows by reconciling durable domain state on each scheduler tick."""

from datetime import datetime, time, timedelta
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from app import application_api, assessment_store, assessment_worker, discovery, document_worker
from app.agent_models import agents, stages
from app.agent_policy import MODES, effective_agent_policy, get_agent, permits
from app.application_models import application_events, applications
from app.application_rules import destinations_for
from app.candidate import candidate, configuration, fingerprint, scope, snapshot, summary
from app.candidate_schemas import Documents
from app.db import audit, config, engine, now
from app.document_api import handoff
from app.document_schemas import DocumentPreparation
from app.document_store import current_package, package_view
from app.geography import locations
from app.integration_store import active_integrations
from app.job_models import vacancies
from app.logging_config import service_logger
from app.models import memberships, profiles, users, workspaces
from app.resources import read_settings

log = service_logger("agent")
FINAL = {"submitted", "cancelled", "blocked", "submission_uncertain", "manual_handoff"}


def context(correlation):
    return SimpleNamespace(state=SimpleNamespace(correlation=correlation))


def readiness(db, actor, owner, policy):
    issues = []

    def issue(condition, message, severity="blocking"):
        if not condition:
            issues.append({"severity": severity, "message": message})

    issue(owner, "Create a candidate profile.")
    issue(config.scheduler_enabled, "Scheduled processing is unavailable in this workspace.")
    issue(read_settings(db, actor).execution_enabled, "Enable workspace execution.")
    if owner:
        sources = discovery.settings_for(db, owner, "job-sources").boards
        external = active_integrations(db, owner, include_gmail=True)
        issue(
            any(source.enabled and source.authorized for source in sources)
            or any(
                item.health.get("status")
                not in {
                    "authentication_required",
                    "authentication_expired",
                    "authorization_restricted",
                }
                for item in external
            ),
            "Enable an authorized discovery source.",
        )
        if policy.mode != "discovery":
            profile = summary(db, owner)
            issue(
                profile["ready_for_assessment"],
                "Complete the verified profile, languages, and job preferences.",
            )
            issue(
                profile["provider_status"] == "connected",
                "Reconnect your OpenAI key in Easy Configuration."
                if profile.get("personal_ai")
                else "The platform AI service is unavailable or unverified.",
            )
            issue(assessment_store.settings_for(db, owner).consent, "Enable AI assessment consent.")
            issue(bool(locations(db, owner).targets), "Review geographic targets.", "warning")
            if MODES.index(policy.mode) >= 2:
                issue(profile["active_cv"], "Upload an active master CV.")
        if policy.mode == "authorized":
            issue(
                config.application_fixture_enabled,
                "The isolated application fixture is unavailable.",
            )
            issue(
                policy.fixture_interview_available is not None,
                "Save an interview availability answer.",
                "warning",
            )
    return issues


def first_instant(policy):
    zone = ZoneInfo(policy.timezone)
    return datetime.combine(now().astimezone(zone).date(), time.min, tzinfo=zone)


def remaining(db, owner, policy, stage):
    maximum = getattr(policy, f"{stage.removesuffix('s')}_limit")
    used = db.scalar(
        sa.select(sa.func.count())
        .select_from(stages)
        .where(
            scope(stages, owner),
            stages.c.stage == stage,
            stages.c.created_at >= first_instant(policy),
        )
    )
    return max(0, maximum - used)


def seen(db, owner, job, stage, key):
    return db.scalar(
        sa.select(
            sa.exists().where(
                scope(stages, owner),
                stages.c.job_id == job,
                stages.c.stage == stage,
                stages.c.input_key == key,
            )
        )
    )


def reserve(db, owner, job, stage, key, **refs):
    db.execute(
        insert(stages)
        .values(candidate_id=owner, job_id=job, stage=stage, input_key=key, **refs)
        .on_conflict_do_nothing()
    )


def save_queue(db, callback):
    try:
        with db.begin_nested():
            return callback()
    except HTTPException:
        return None


def account_rows(db):
    return (
        db.execute(
            sa.select(
                profiles.c.id.label("candidate_id"),
                profiles.c.workspace_id,
                profiles.c.owner_user_id.label("user_id"),
            )
            .join(agents, agents.c.candidate_id == profiles.c.id)
            .join(users, users.c.id == profiles.c.owner_user_id)
            .join(workspaces, workspaces.c.id == profiles.c.workspace_id)
            .join(
                memberships,
                sa.and_(
                    memberships.c.user_id == users.c.id,
                    memberships.c.workspace_id == profiles.c.workspace_id,
                ),
            )
            .where(
                agents.c.state == "active",
                sa.or_(agents.c.next_tick_at.is_(None), agents.c.next_tick_at <= now()),
                profiles.c.status == "active",
                users.c.status == "active",
                ~users.c.must_change_password,
                workspaces.c.status == "active",
            )
            .order_by(agents.c.next_tick_at.asc().nulls_first(), agents.c.id)
            .limit(20)
        )
        .mappings()
        .all()
    )


def dispatch():
    with engine.connect() as db:
        accounts = account_rows(db)
    for actor in accounts:
        try:
            with engine.begin() as db:
                owner = candidate(db, actor, lock=True)
                agent = get_agent(db, owner)
                if (
                    not agent
                    or agent.state != "active"
                    or (agent.next_tick_at and agent.next_tick_at > now())
                ):
                    continue
                db.execute(
                    agents.update()
                    .where(agents.c.id == agent.id)
                    .values(next_tick_at=now() + timedelta(seconds=30))
                )
                if read_settings(db, actor).execution_enabled:
                    advance(db, actor, owner, agent)
        except Exception as error:  # noqa: BLE001
            log.warning("agent.tick_failed", extra={"error_category": type(error).__name__})


def queue_sources(db, actor, owner, agent, policy, correlation):
    external = active_integrations(db, owner)
    boards = discovery.settings_for(db, owner, "job-sources").boards
    feeds = any(row.enabled and row.authorized for row in boards) or any(
        row.provider in discovery.EMPLOYER_PROVIDERS for row in external
    )
    api = any(row.provider not in discovery.EMPLOYER_PROVIDERS for row in external)
    for channel, field, interval, available in (
        ("api", "next_discovery_at", policy.discovery_minutes, api),
        ("feeds", "next_feed_at", policy.employer_feed_minutes, feeds),
    ):
        due = agent[field]
        if due is not None and due > now():
            continue
        if available and not save_queue(
            db,
            lambda channel=channel: discovery.enqueue(
                db,
                actor,
                owner,
                correlation,
                trigger="agent",
                source_kind=channel,
            ),
        ):
            continue
        db.execute(
            agents.update()
            .where(agents.c.id == agent.id)
            .values({field: now() + timedelta(minutes=interval)})
        )


def advance(db, actor, owner, agent):
    policy = effective_agent_policy(db, agent.policy)
    correlation = uuid4()
    from app import enrichment
    from app.job_store import event

    pending_jobs = (
        db.execute(
            sa.select(vacancies)
            .where(
                scope(vacancies, owner),
                vacancies.c.state == "details_pending",
                vacancies.c.merged_into.is_(None),
            )
            .order_by(vacancies.c.last_seen_at.desc(), vacancies.c.id)
            .limit(100)
        )
        .mappings()
        .all()
    )
    retrieval = enrichment.states(db, owner, pending_jobs)
    for job in pending_jobs:
        info = retrieval[job.id]
        if info["state"] == "retrieval_unavailable" and not info["recorded"]:
            event(
                db,
                owner,
                job.id,
                "enrichment",
                {"key": info["key"], "attempt": 0, "reason": info["reason"]},
            )
        if info["state"] in {"retrieval_available", "retry_pending"} and permits(
            db, owner, "discovery"
        ):
            save_queue(
                db,
                lambda job=job, info=info: enrichment.queue(
                    db, actor, owner, job, correlation, info, "agent"
                ),
            )
            break
    queue_sources(db, actor, owner, agent, policy, correlation)
    if not permits(db, owner, "assessment"):
        return
    assessment_limit = min(
        remaining(db, owner, policy, "assessment"),
        assessment_store.settings_for(db, owner).batch_size,
    )
    document_policy = Documents.model_validate(configuration(db, owner, "documents"))
    document_limit = (
        min(remaining(db, owner, policy, "documents"), document_policy.max_batch)
        if permits(db, owner, "documents")
        else 0
    )
    application_limit = (
        remaining(db, owner, policy, "application") if permits(db, owner, "application") else 0
    )
    pending = db.scalar(
        sa.select(sa.func.count())
        .select_from(applications)
        .where(
            scope(applications, owner),
            applications.c.state.not_in(FINAL),
        )
    )
    pending_limit = policy.pending_limit
    if policy.mode == "supervised":
        from app.delegation import DOMAIN, basis

        delegation = snapshot(db, owner, DOMAIN)
        if delegation and delegation.value:
            fields = delegation.value["scope"]
            try:
                if basis(db, actor, owner, fields) == delegation.value:
                    pending_limit = min(pending_limit, fields["pending"])
            except HTTPException:
                pass
    application_limit = min(application_limit, max(0, pending_limit - pending))
    assess, documents = [], []
    rows = db.execute(
        sa.select(vacancies)
        .where(
            scope(vacancies, owner),
            vacancies.c.merged_into.is_(None),
            vacancies.c.state.not_in(("applied", "skipped", "archived")),
        )
        .order_by(vacancies.c.last_seen_at.desc(), vacancies.c.id)
        .limit(100)
    ).mappings()
    profile = assessment_store.profile_inputs(db, owner)
    if profile["coverage"]["cv_analysis_pending"]:
        return
    for job in rows:
        inputs = assessment_store.current_inputs(db, owner, job, profile=profile)
        result = assessment_store.view(db, owner, job, inputs)
        if not result["current"]:
            settings = inputs["settings"]
            if (
                len(assess) < assessment_limit
                and settings.consent
                and not result["method_changed"]
                and not result["blocking_reason"]
            ):
                key = inputs["policy_key"]
                key = stage_key(db, owner, key)
                if not seen(db, owner, job.id, "assessment", key):
                    assess.append((job.id, key))
            continue
        if (
            not job.details.get("employer")
            or result["state"] != "qualified"
            or (not document_limit and not application_limit)
        ):
            continue
        package = current_package(db, owner, job.id)
        status = (
            package_view(db, actor, owner, package, check_files=False)["status"]
            if package
            else "missing"
        )
        if status in {"missing", "stale"} and len(documents) < document_limit:
            key = stage_key(
                db,
                owner,
                str(result["decision"]["id"]),
                "documents",
                "writing-style",
                "active-master-cv",
            )
            if not seen(db, owner, job.id, "documents", key):
                documents.append((job.id, key))
        if status == "ready" and application_limit:
            created = save_queue(
                db,
                lambda job=job, package=package: draft(
                    db, actor, owner, policy, job, package, correlation
                ),
            )
            application_limit -= int(bool(created))
    if assess:
        enqueue_assessment(db, actor, owner, assess, correlation)
    if documents:
        enqueue_documents(db, actor, owner, documents, document_policy, correlation)
    if permits(db, owner, "submission"):
        advance_applications(db, actor, owner, policy, correlation)


def stage_key(db, owner, key, *domains):
    revisions = [
        snapshot(db, owner, domain)
        for domain in (*domains, "ai-provider", "ai-key-revision", "ai-routing", "ai-budgets")
    ]
    return fingerprint([key, *(row.version if row else 0 for row in revisions)])


def enqueue_assessment(db, actor, owner, jobs, correlation):
    run = save_queue(
        db,
        lambda: assessment_worker.enqueue(
            db, actor, owner, [job for job, _ in jobs], "assess", correlation, trigger="agent"
        ),
    )
    if run:
        for job, key in jobs:
            reserve(db, owner, job, "assessment", key, run_id=run)


def enqueue_documents(db, actor, owner, jobs, policy, correlation):
    options = DocumentPreparation().model_dump(mode="json", exclude={"job_ids"})
    run = save_queue(
        db,
        lambda: document_worker.enqueue(
            db,
            actor,
            owner,
            [job for job, _ in jobs],
            options,
            policy.max_ai_calls,
            correlation,
            trigger="agent",
        ),
    )
    if run:
        for job, key in jobs:
            reserve(db, owner, job, "documents", key, run_id=run)


def draft(db, actor, owner, policy, job, package, correlation):
    if db.scalar(
        sa.select(
            sa.exists().where(
                scope(applications, owner),
                applications.c.job_id == job.id,
                applications.c.state != "cancelled",
            )
        )
    ) or seen(db, owner, job.id, "application", package.fingerprint):
        return False
    choices = destinations_for(handoff(package.id, actor, db), config.application_fixture_enabled)
    destination = next((choice for choice in choices if choice["provider"] == "fixture"), None)
    if destination:
        method = "fixture_api" if "fixture_api" in destination["methods"] else "fixture_playwright"
        answer = policy.fixture_interview_available
    elif choices and policy.mode == "supervised":
        from app.delegation import choose

        destination, method, answer = choose(db, actor, owner, job, choices), "manual", None
    else:
        return False
    entry = application_api.prepare(
        job.id,
        application_api.Preparation(
            package_id=package.id,
            destination=destination["url"],
            method=method,
            answer=answer,
        ),
        context(correlation),
        actor,
        db,
    )
    reserve(db, owner, job.id, "application", package.fingerprint, application_id=entry["id"])
    return True


def advance_applications(db, actor, owner, policy, correlation):
    candidates = (
        db.execute(
            sa.select(applications)
            .join(
                stages,
                sa.and_(
                    stages.c.application_id == applications.c.id, stages.c.stage == "application"
                ),
            )
            .where(scope(applications, owner), applications.c.state == "prepared")
            .order_by(applications.c.created_at)
            .limit(20)
        )
        .mappings()
        .all()
    )
    browser_available = None
    for row in candidates:
        method = row.manifest["method"]
        if method == "manual" and row.manifest["destination"]["provider"] == "external":
            from app.delegation import advance_direct

            if (
                browser_available is None
                and remaining(db, owner, policy, "submission")
                and save_queue(
                    db, lambda row=row: advance_direct(db, actor, row, context(correlation))
                )
            ):
                browser_available = 0
            continue
        if method == "fixture_playwright":
            if browser_available is None:
                from app.browser_api import live_capacity

                browser_available = live_capacity()["available"]
            if not browser_available:
                continue
        if method == "fixture_playwright" and row.browser_prepared_key != row.manifest_key:
            if not seen(db, owner, row.job_id, "browser", row.manifest_key):

                def enqueue_browser(row=row):
                    application_api.verify_current(db, actor, row)
                    application_api.validate_execution_method(db, actor, row)
                    application_api.transition(
                        db,
                        context(correlation),
                        actor,
                        row,
                        "queued",
                        queued_at=now(),
                        preparation_only=True,
                    )
                    reserve(
                        db, owner, row.job_id, "browser", row.manifest_key, application_id=row.id
                    )
                    return True

                if save_queue(db, enqueue_browser):
                    browser_available = 0
            continue
        if (
            policy.mode != "authorized"
            or not policy.fixture_authorized
            or method not in {"fixture_api", "fixture_playwright"}
            or policy.fixture_interview_available is None
            or policy.fixture_interview_available != row.manifest["screening"]["answer"]["value"]
        ):
            continue
        if db.scalar(
            sa.select(
                sa.exists().where(
                    application_events.c.application_id == row.id,
                    application_events.c.event.in_(("paused", "auth_required")),
                )
            )
        ):
            continue
        if not remaining(db, owner, policy, "submission"):
            return

        def authorize(row=row):
            application_api.verify_current(db, actor, row)
            application_api.validate_execution_method(db, actor, row)
            approved = application_api.approve(
                row.id,
                application_api.Authorization(manifest_key=row.manifest_key, authorize=True),
                context(correlation),
                actor,
                db,
            )
            reserve(db, owner, row.job_id, "submission", row.manifest_key, application_id=row.id)
            application_api.transition(
                db,
                context(correlation),
                actor,
                row,
                "queued",
                queued_at=now(),
                preparation_only=False,
                approval={**approved["approval"], "source": "agent_fixture"},
            )
            audit(db, correlation, "agent.fixture_authorized", "application", actor, row.id)

        save_queue(db, authorize)
