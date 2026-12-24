"""Authenticated entry points for the candidate's discovery workspace."""

from datetime import date, timedelta
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy.dialects.postgresql import insert

from app import enrichment, personal_ai, vacancy_search
from app.application_models import applications
from app.candidate import candidate, configuration, fingerprint, scope, validated, version
from app.candidate_schemas import Strict
from app.db import audit, config, engine, now, owned
from app.discovery import CONFIGS, TASK, enqueue, next_discovery, publish, query_view, settings_for
from app.job_adapters import CAPABILITIES, FeedError, alert_items, discover
from app.job_models import (
    descriptions,
    discovery_runs,
    duplicates,
    job_events,
    job_imports,
    listings,
    queries,
    vacancies,
)
from app.job_schemas import Alert, Application, Board, Posting, Reason, SearchQuery, Separation
from app.job_store import (
    assessment_plan,
    effective_availability,
    event,
    persist,
    record,
    saved_description,
    stage_inputs,
)
from app.models import runs, schedules
from app.resources import save
from app.security import DB, Actor, rate_limit

router = APIRouter()


def paged(db, query, limit, offset):
    return [dict(row) for row in db.execute(query.limit(limit).offset(offset)).mappings()]


def job_filter(owner):
    return sa.and_(scope(vacancies, owner), vacancies.c.merged_into.is_(None))


def vacancy_view(row):
    expired = effective_availability(row)
    data = dict(row)
    applied = row.state == "applied"
    data["availability"] = expired
    data["state"] = assessment_plan(row.state, expired, row.state == "pending_assessment")
    data["previously_applied"] = applied
    return data


@router.get("/job-sources")
def sources(actor: Actor, db: DB):
    owner = candidate(db, actor)
    configured = settings_for(db, owner, "job-sources").boards
    reports = db.scalars(
        sa.select(discovery_runs.c.report)
        .where(
            scope(discovery_runs, owner),
        )
        .order_by(discovery_runs.c.created_at.desc())
        .limit(30)
    )
    recent = {}
    for report in reports:
        for label, item in report["sources"].items():
            if item["status"] in {"completed", "failed"}:
                recent.setdefault(label, item)
    capabilities = {name: dict(value) for name, value in CAPABILITIES.items()}
    for adapter in ("greenhouse", "lever"):
        boards = [board for board in configured if board.adapter == adapter]
        active = [board for board in boards if board.enabled and board.authorized]
        samples = [
            recent.get(f"{board.adapter}:{board.region}:{board.account.casefold()}", {})
            for board in active
        ]
        if active:
            status = (
                "operational on last run"
                if any(item.get("status") == "completed" for item in samples)
                else (
                    "temporarily unavailable"
                    if any(item.get("status") == "failed" for item in samples)
                    else "configured"
                )
            )
        else:
            status = "disabled" if boards else "not configured"
        capabilities[adapter]["status"] = status
    return {
        "capabilities": capabilities,
        "boards": [board.model_dump(mode="json") for board in configured],
        "scheduler_available": config.scheduler_enabled,
    }


@router.post("/job-sources/validate")
def validate_source(board: Board, actor: Actor):
    if not board.authorized:
        raise HTTPException(422, "Confirm permission before contacting the employer feed")
    rate_limit(f"discovery-validate:{actor.user_id}", 12, 3600)
    try:
        records, malformed, count = discover(board, 8, 2 * 1024**2, 20)
    except FeedError as error:
        return {"status": "temporarily unavailable", "message": str(error)}
    return {
        "status": "connected",
        "listings": count,
        "sample_valid": len(records),
        "sample_malformed": malformed,
    }


@router.get("/discovery/field-schemas")
def discovery_field_schemas(actor: Actor):
    return {
        **{domain: schema.model_json_schema() for domain, schema in CONFIGS.items()},
        "query": SearchQuery.model_json_schema(),
        "board": Board.model_json_schema(),
    }


@router.get("/discovery/configuration")
def discovery_config(actor: Actor, db: DB):
    owner = candidate(db, actor)
    schedule = db.scalar(
        sa.select(schedules.c.next_execution_at).where(
            owned(schedules, actor),
            schedules.c.task_type == TASK,
        )
    )
    return {
        **{domain: settings_for(db, owner, domain).model_dump(mode="json") for domain in CONFIGS},
        "next_execution_at": schedule,
        "scheduler_available": config.scheduler_enabled,
    }


@router.put("/discovery/configuration/{domain}")
def save_config(domain: str, data: dict, request: Request, actor: Actor, db: DB):
    if domain not in CONFIGS:
        raise HTTPException(404, "Unknown discovery setting")
    clean = validated(CONFIGS[domain], data)
    owner = candidate(db, actor, lock=True, create=True)
    number = version(db, owner, domain, clean)
    if domain == "discovery-schedule":
        schedule = CONFIGS[domain].model_validate(clean)
        if schedule.enabled and not config.scheduler_enabled:
            raise HTTPException(409, "Discovery scheduling is disabled on this server")
        from app.integration_store import active_integrations

        if schedule.enabled and not (
            active_integrations(db, owner)
            or any(
                row.enabled and row.authorized
                for row in settings_for(db, owner, "job-sources").boards
            )
        ):
            raise HTTPException(409, "Enable an authorized source before scheduling discovery")
        save(
            db,
            schedules,
            actor,
            {
                "task_type": TASK,
                "configuration": clean,
                "timezone": schedule.timezone,
                "enabled": schedule.enabled,
                "next_execution_at": next_discovery(schedule, now(), initial=True),
                "updated_at": now(),
            },
            "task_type",
        )
    audit(
        db,
        request.state.correlation,
        "discovery.configuration_saved",
        "candidate",
        actor,
        owner,
        {"domain": domain, "version": number},
    )
    return clean


@router.get("/job-search-queries")
def search_queries(actor: Actor, db: DB):
    owner = candidate(db, actor)
    preferences = configuration(db, owner, "jobs")
    preferred = list(dict.fromkeys(preferences["roles"] + preferences.get("alternative_roles", [])))
    return {"queries": query_view(db, owner), "suggested_keywords": preferred[:50]}


@router.post("/job-search-queries", status_code=201)
@router.put("/job-search-queries/{query_id}")
def save_query(
    data: SearchQuery, request: Request, actor: Actor, db: DB, query_id: UUID | None = None
):
    owner = candidate(db, actor, lock=True, create=True)
    fields = {"value": data.model_dump(mode="json")}
    if query_id:
        statement = queries.update().where(
            scope(queries, owner),
            queries.c.id == query_id,
            queries.c.archived_at.is_(None),
        )
    else:
        if len(query_view(db, owner)) >= 100:
            raise HTTPException(409, "Archive a search query before adding more")
        fields["candidate_id"] = owner
        statement = queries.insert()
    saved = db.scalar(statement.values(**fields).returning(queries.c.id))
    if not saved:
        raise HTTPException(404, "Search query not found")
    audit(db, request.state.correlation, "discovery.query_saved", "job_query", actor, saved)
    return {"id": saved}


@router.delete("/job-search-queries/{query_id}", status_code=204)
def archive_query(query_id: UUID, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    removed = db.scalar(
        queries.update()
        .where(
            scope(queries, owner),
            queries.c.id == query_id,
            queries.c.archived_at.is_(None),
        )
        .values(archived_at=now())
        .returning(queries.c.id)
    )
    if not removed:
        raise HTTPException(404, "Search query not found")
    audit(db, request.state.correlation, "discovery.query_archived", "job_query", actor, removed)


@router.post("/discovery/run", status_code=202)
@router.post("/job-search-queries/{query_id}/run", status_code=202)
def run_now(request: Request, actor: Actor, query_id: UUID | None = None):
    rate_limit(f"discovery-run:{actor.user_id}", 30, 3600)
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True, create=True)
        execution = enqueue(db, actor, owner, request.state.correlation, query_id=query_id)
    if not publish(execution) and not config.scheduler_enabled:
        with engine.begin() as db:
            db.execute(
                runs.update()
                .where(runs.c.id == execution, runs.c.status == "queued")
                .values(
                    status="failed",
                    completed_at=now(),
                    error_summary="The task broker is unavailable",
                )
            )
        raise HTTPException(503, "The task broker is unavailable")
    return {"id": execution, "status": "queued"}


def report_view(row):
    result = dict(row)
    report = {**row.report}
    state = row.execution_status
    if state == "failed" and report["status"] in {"queued", "running"}:
        report.update(status="failed", error=row.error_summary)
    result["report"] = report
    return result


def report_query(owner):
    return (
        sa.select(
            discovery_runs,
            runs.c.status.label("execution_status"),
            runs.c.started_at,
            runs.c.completed_at,
            runs.c.trigger_type,
            runs.c.error_summary,
        )
        .join(runs)
        .where(scope(discovery_runs, owner))
    )


@router.get("/discovery/runs")
def discovery_history(
    actor: Actor, db: DB, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)
):
    owner = candidate(db, actor)
    rows = db.execute(
        report_query(owner)
        .order_by(
            discovery_runs.c.created_at.desc(),
            discovery_runs.c.id,
        )
        .limit(limit)
        .offset(offset)
    ).mappings()
    return [report_view(row) for row in rows]


@router.get("/discovery/runs/{execution_id}")
def discovery_result(execution_id: UUID, actor: Actor, db: DB):
    row = (
        db.execute(
            report_query(candidate(db, actor)).where(
                discovery_runs.c.execution_id == execution_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Discovery run not found")
    return report_view(row)


@router.post("/discovery/runs/{execution_id}/cancel")
def cancel_discovery(execution_id: UUID, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor)
    row = (
        db.execute(
            report_query(owner)
            .where(
                discovery_runs.c.execution_id == execution_id,
            )
            .with_for_update(of=runs)
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Discovery run not found")
    if row.execution_status not in {"queued", "running"}:
        raise HTTPException(409, "The discovery run has already finished")
    report = {
        **row.report,
        "status": "cancelled" if row.execution_status == "queued" else "cancelling",
    }
    db.execute(
        discovery_runs.update()
        .where(discovery_runs.c.id == row.id)
        .values(
            cancelled_at=now(),
            report=report,
        )
    )
    if row.execution_status == "queued":
        db.execute(
            runs.update()
            .where(runs.c.id == execution_id)
            .values(
                status="succeeded",
                completed_at=now(),
                result={"discovery_status": "cancelled"},
            )
        )
    audit(
        db,
        request.state.correlation,
        "discovery.cancellation_requested",
        "execution",
        actor,
        execution_id,
    )
    return {"status": report["status"]}


@router.get("/discovery/statistics")
def statistics(actor: Actor, db: DB):
    owner = candidate(db, actor)
    current = now()
    terms = job_filter(owner)
    newer = current.replace(hour=0, minute=0, second=0, microsecond=0)
    count = sa.func.count()
    totals = (
        db.execute(
            sa.select(
                count.label("vacancies"),
                count.filter(vacancies.c.created_at >= newer).label("new_today"),
                count.filter(vacancies.c.created_at >= newer - timedelta(days=6)).label("new_week"),
                count.filter(vacancies.c.state == "applied").label("previously_applied"),
                count.filter(vacancies.c.state == "skipped_manual").label("skipped"),
                count.filter(
                    vacancies.c.state.in_(("skipped_preference", "preference_review"))
                ).label("preference_filtered"),
                count.filter(vacancies.c.state == "details_pending").label("missing_details"),
                count.filter(
                    vacancies.c.details["expires"].as_string() < current.date().isoformat()
                ).label("expired"),
                count.filter(
                    vacancies.c.state == "pending_assessment",
                    sa.func.coalesce(vacancies.c.details["expires"].as_string(), "9999")
                    >= current.date().isoformat(),
                    sa.func.coalesce(
                        vacancies.c.details["availability"].as_string(), "unknown"
                    ).not_in(("closed", "removed")),
                ).label("pending_assessment"),
            ).where(terms)
        )
        .mappings()
        .one()
    )
    pending_duplicates = db.scalar(
        sa.select(count)
        .select_from(duplicates)
        .where(
            scope(duplicates, owner),
            duplicates.c.status == "pending",
        )
    )
    source_total = db.scalar(sa.select(count).select_from(listings).where(scope(listings, owner)))
    latest = discovery_history(actor, db, limit=1, offset=0)
    return {
        **totals,
        "consolidated_listings": max(0, source_total - totals["vacancies"]),
        "potential_duplicates": pending_duplicates,
        "last_run": latest[0] if latest else None,
        "next_run": db.scalar(
            sa.select(schedules.c.next_execution_at).where(
                owned(schedules, actor),
                schedules.c.task_type == TASK,
            )
        ),
    }


def import_result(db, owner, kind, payload, result=None):
    checksum = fingerprint(payload)
    condition = (
        scope(job_imports, owner),
        job_imports.c.kind == kind,
        job_imports.c.checksum == checksum,
    )
    existing = db.scalar(sa.select(job_imports.c.result).where(*condition))
    if result is None:
        return existing
    db.execute(
        insert(job_imports)
        .values(
            candidate_id=owner,
            kind=kind,
            checksum=checksum,
            result=result,
        )
        .on_conflict_do_nothing(index_elements=["candidate_id", "kind", "checksum"])
    )
    return result


def ingest(db, owner, posting, method):
    try:
        return persist(db, owner, posting, method)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.post("/jobs/import-url", status_code=201)
@router.post("/jobs/import-description", status_code=201)
def import_job(data: Posting, request: Request, actor: Actor, db: DB):
    rate_limit(f"job-import:{actor.user_id}", 100, 3600)
    owner = candidate(db, actor, create=True, lock=True)
    result = ingest(db, owner, data, "manual")
    result["retrieval"] = (
        "description supplied"
        if data.description
        else "paste a job description to complete this vacancy"
    )
    import_result(db, owner, "manual", data.model_dump(mode="json"), result)
    audit(db, request.state.correlation, "job.imported", "vacancy", actor, UUID(result["job_id"]))
    return result


@router.post("/jobs/import-alert", status_code=201)
def import_alert(data: Alert, request: Request, actor: Actor, db: DB):
    rate_limit(f"job-alert:{actor.user_id}", 25, 3600)
    owner = candidate(db, actor, create=True, lock=True)
    payload = data.model_dump()
    existing = import_result(db, owner, "alert", payload)
    if existing is not None:
        return {**existing, "duplicate_import": True}
    try:
        postings, received, identifier = alert_items(data.content, data.format, data.source)
    except (ValueError, TypeError, LookupError, UnicodeError, RecursionError):
        raise HTTPException(422, "This job alert could not be decoded") from None
    if not postings:
        raise HTTPException(422, "No supported direct job links were found in this alert")
    jobs = [ingest(db, owner, posting, "alert")["job_id"] for posting in postings]
    result = {
        "jobs": list(dict.fromkeys(jobs)),
        "links": len(postings),
        "received": received,
        "identifier": identifier,
        "duplicate_import": False,
    }
    audit(
        db,
        request.state.correlation,
        "job.alert_imported",
        "candidate",
        actor,
        owner,
        {"links": len(postings)},
    )
    return import_result(db, owner, "alert", payload, result)


@router.post("/jobs/import-previous-application", status_code=201)
def import_application(data: Application, request: Request, actor: Actor, db: DB):
    rate_limit(f"job-import:{actor.user_id}", 100, 3600)
    if data.applied_on > now().date():
        raise HTTPException(422, "Application date cannot be in the future")
    owner = candidate(db, actor, create=True, lock=True)
    payload = data.model_dump(mode="json")
    existing = import_result(db, owner, "previous_application", payload)
    if existing:
        return {**existing, "duplicate_import": True}
    result = ingest(db, owner, data.posting, "manual")
    job = record(db, owner, UUID(result["job_id"]))
    application = {key: value for key, value in payload.items() if key != "posting"}
    db.execute(
        vacancies.update()
        .where(vacancies.c.id == job.id)
        .values(
            state="applied",
            decision={**job.decision, "application": application},
        )
    )
    event(db, owner, job.id, "previous_application_imported", application)
    audit(
        db, request.state.correlation, "job.previous_application_imported", "vacancy", actor, job.id
    )
    return import_result(db, owner, "previous_application", payload, result)


@router.get("/jobs/import-history")
def import_history(
    actor: Actor, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    query = (
        sa.select(job_imports)
        .where(scope(job_imports, candidate(db, actor)))
        .order_by(
            job_imports.c.created_at.desc(),
            job_imports.c.id,
        )
    )
    return paged(db, query, limit, offset)


@router.get("/jobs/duplicates")
def duplicate_list(
    actor: Actor, db: DB, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    owner = candidate(db, actor)
    left, right = vacancies.alias("left_job"), vacancies.alias("right_job")
    query = (
        sa.select(
            duplicates,
            left.c.details.label("left_job"),
            right.c.details.label("right_job"),
        )
        .join(left, left.c.id == duplicates.c.left_id)
        .join(right, right.c.id == duplicates.c.right_id)
        .where(
            scope(duplicates, owner),
            duplicates.c.status == "pending",
        )
        .order_by(duplicates.c.created_at.desc(), duplicates.c.id)
    )
    return paged(db, query, limit, offset)


@router.post("/jobs/duplicates/{duplicate_id}/{action}")
def resolve_duplicate(duplicate_id: UUID, action: str, request: Request, actor: Actor, db: DB):
    if action not in {"confirm", "reject"}:
        raise HTTPException(404, "Unknown duplicate action")
    owner = candidate(db, actor, lock=True)
    pair = (
        db.execute(
            sa.select(duplicates).where(
                scope(duplicates, owner),
                duplicates.c.id == duplicate_id,
                duplicates.c.status == "pending",
            )
        )
        .mappings()
        .one_or_none()
    )
    if not pair:
        raise HTTPException(404, "Pending duplicate review not found")
    job = record(db, owner, pair.left_id)
    other = record(db, owner, pair.right_id)
    order = {"applied": 3, "requires_review": 2, "skipped_manual": 1}
    if order.get(other.state, 0) > order.get(job.state, 0):
        job, other = other, job
    if action == "confirm":
        has_active_application = db.scalar(
            sa.select(
                sa.exists().where(
                    scope(applications, owner),
                    applications.c.job_id.in_((job.id, other.id)),
                    applications.c.state.not_in(("cancelled", "submitted")),
                )
            )
        )
        if has_active_application:
            raise HTTPException(
                409, "Resolve or cancel the active application before merging vacancies"
            )
        db.execute(
            listings.update()
            .where(
                scope(listings, owner),
                listings.c.job_id == other.id,
            )
            .values(job_id=job.id)
        )
        db.execute(
            vacancies.update()
            .where(
                scope(vacancies, owner),
                sa.or_(vacancies.c.id == other.id, vacancies.c.merged_into == other.id),
            )
            .values(merged_into=job.id)
        )
        merged_decision = {**other.decision, **job.decision}
        detail = {
            **other.details,
            **{key: value for key, value in job.details.items() if value is not None},
        }
        jd = saved_description(db, owner, other)
        state = job.state
        if state == "details_pending" and jd and jd.metadata["complete"]:
            state = "pending_assessment"
        db.execute(
            vacancies.update()
            .where(vacancies.c.id == job.id)
            .values(
                decision=merged_decision,
                details=detail,
                state=state,
                last_seen_at=max(job.last_seen_at, other.last_seen_at),
            )
        )
        db.execute(
            duplicates.update()
            .where(
                scope(duplicates, owner),
                duplicates.c.status == "pending",
                duplicates.c.id != pair.id,
                sa.or_(duplicates.c.left_id == other.id, duplicates.c.right_id == other.id),
            )
            .values(status="superseded", resolved_at=now())
        )
    status = "confirmed" if action == "confirm" else "rejected"
    db.execute(
        duplicates.update()
        .where(duplicates.c.id == pair.id)
        .values(
            status=status,
            resolved_at=now(),
        )
    )
    event(db, owner, job.id, f"duplicate_{status}", {"related_job_id": str(other.id)})
    audit(db, request.state.correlation, f"job.duplicate_{status}", "vacancy", actor, job.id)
    return {"id": job.id, "status": status}


def processing_jobs(db, owner):
    from app.assessment_models import assessment_runs
    from app.document_models import document_runs

    processing = {}
    for table, stage in ((document_runs, "document_preparation"), (assessment_runs, "assessment")):
        for record_status, config_data, report in db.execute(
            sa.select(runs.c.status, table.c.configuration, table.c.report)
            .join(runs, runs.c.id == table.c.execution_id)
            .where(scope(table, owner), runs.c.status.in_(("running", "queued")))
        ):
            finished = {item["job_id"] for item in report.get("items", []) if "job_id" in item}
            for identifier in config_data.get("jobs", []):
                if identifier not in finished:
                    processing[identifier] = stage + "_" + record_status
    return processing


def application_states(db, owner, ids):
    from app.application_api import effective_state

    rows = db.execute(
        sa.select(applications)
        .where(
            scope(applications, owner),
            applications.c.job_id.in_(ids),
            applications.c.state.not_in(("cancelled", "failed")),
        )
        .distinct(applications.c.job_id)
        .order_by(applications.c.job_id, applications.c.created_at.desc(), applications.c.id.desc())
    ).mappings()
    return {row.job_id: {"id": row.id, "state": effective_state(row)} for row in rows}


def candidate_status(job, assessment, processing, retrieval, application=None):
    if application:
        return {
            "awaiting_approval": "ready_for_review",
            "submission_uncertain": "submission_needs_confirmation",
            "confirmed": "submitted",
        }.get(application["state"], application["state"])

    if job.state in {"applied", "skipped_manual"}:
        return "applied" if job.state == "applied" else "skipped"
    if processing:
        return (
            "preparing_application"
            if processing.startswith("document")
            else ("assessment_queued" if processing.endswith("queued") else "assessing")
        )
    if retrieval:
        return {
            "retrieving": "finding_job_details",
            "retrieval_available": "ready_for_retrieval",
            "retry_pending": "retry_pending",
        }.get(retrieval, "job_description_needed")
    if assessment:
        state = assessment["state"]
        if state.startswith("skipped_"):
            return (
                "not_qualified"
                if state
                in {"skipped_language", "skipped_low_match", "skipped_mandatory_requirement"}
                else "skipped"
            )
        if state == "requires_review":
            return "needs_confirmation"
        if state != "pending_assessment":
            return state
    return "ready_for_assessment" if job.state == "pending_assessment" else job.state


@router.get("/jobs")
def vacancy_list(
    actor: Actor,
    db: DB,
    q: str = Query("", max_length=250),
    source: str = Query("", max_length=40),
    employer: str = Query("", max_length=250),
    title: str = Query("", max_length=250),
    country: str = Query("", max_length=80),
    city: str = Query("", max_length=100),
    employment_type: str = Query("", max_length=80),
    work_arrangement: str = Query("", max_length=80),
    state: str = Query("", max_length=40),
    availability: str = Query("", max_length=40),
    discovered_after: str = Query("", pattern=r"^(|\d{4}-\d{2}-\d{2})$"),
    posted_after: str = Query("", pattern=r"^(|\d{4}-\d{2}-\d{2})$"),
    review: bool = False,
    order: str = Query("recent", pattern=r"^(recent|oldest|title)$"),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    owner = candidate(db, actor)
    condition = [job_filter(owner)]
    details = vacancies.c.details
    for field, term in (
        ("employer", employer),
        ("title", title),
        ("country", country),
        ("city", city),
        ("employment_type", employment_type),
        ("work_arrangement", work_arrangement),
    ):
        if term:
            condition.append(details[field].as_string().icontains(term, autoescape=True))
    if q:
        condition.append(
            sa.or_(
                *(
                    details[field].as_string().icontains(q, autoescape=True)
                    for field in ("employer", "title", "location")
                )
            )
        )
    if source:
        condition.append(
            sa.exists(
                sa.select(listings.c.id).where(
                    listings.c.job_id == vacancies.c.id,
                    listings.c.source == source,
                )
            )
        )
    if posted_after:
        condition.append(details["posted"].as_string() >= posted_after)
    if discovered_after:
        condition.append(sa.cast(vacancies.c.created_at, sa.String) >= discovered_after)
    if state:
        condition.append(vacancies.c.state == state)
    expired = details["expires"].as_string() < now().date().isoformat()
    if availability:
        condition.append(
            expired
            if availability == "expired"
            else sa.and_(
                sa.func.coalesce(details["availability"].as_string(), "unknown") == availability,
                ~sa.func.coalesce(expired, False),
            )
        )
    if review:
        condition.append(
            sa.exists(
                sa.select(duplicates.c.id).where(
                    duplicates.c.status == "pending",
                    sa.or_(
                        duplicates.c.left_id == vacancies.c.id,
                        duplicates.c.right_id == vacancies.c.id,
                    ),
                )
            )
        )
    ordering = {
        "recent": vacancies.c.created_at.desc(),
        "oldest": vacancies.c.created_at,
        "title": details["title"].as_string(),
    }
    platforms = (
        sa.select(sa.func.array_agg(sa.distinct(listings.c.source)))
        .where(
            listings.c.job_id == vacancies.c.id,
        )
        .scalar_subquery()
        .label("platforms")
    )
    query = (
        sa.select(vacancies, platforms).where(*condition).order_by(ordering[order], vacancies.c.id)
    )
    from app.assessment_models import decisions as assessment_decisions
    from app.assessment_store import current_inputs, profile_inputs
    from app.assessment_store import view as assessment_view

    rows = db.execute(query.limit(limit).offset(offset)).mappings().all()
    assessed = set(
        db.scalars(
            sa.select(assessment_decisions.c.job_id)
            .where(
                scope(assessment_decisions, owner),
                assessment_decisions.c.job_id.in_([row.id for row in rows]),
            )
            .distinct()
        )
    )
    processing = processing_jobs(db, owner)
    profile = profile_inputs(db, owner) if rows else None
    applications_by_job = application_states(db, owner, [r.id for r in rows])
    retrieval = enrichment.states(db, owner, rows)
    items = []
    for row in rows:
        item = vacancy_view(row)
        if row.id in retrieval:
            item["retrieval"] = retrieval[row.id]["state"]
        if str(row.id) in processing:
            item["processing"] = processing[str(row.id)]
        if row.id in assessed or (row.state == "pending_assessment" and not item.get("processing")):
            assessment = assessment_view(
                db, owner, row, current_inputs(db, owner, row, profile=profile)
            )
            result = (
                (assessment["decision"] or {}).get("result", {}) if assessment["current"] else {}
            )
            item["assessment_summary"] = {
                "state": "assessment_failed" if result.get("error") else assessment["state"],
                "score": result.get("score"),
                "threshold": result.get("threshold"),
                "language": result.get("language", {}).get("status"),
            }
        item["candidate_status"] = candidate_status(
            row,
            item.get("assessment_summary"),
            item.get("processing"),
            item.get("retrieval"),
            applications_by_job.get(row.id),
        )
        if row.id not in assessed:
            item.pop("assessment_summary", None)
        items.append(item)
    total = db.scalar(sa.select(sa.func.count()).select_from(vacancies).where(*condition))
    return {"items": items, "total": total}


@router.get("/jobs/{job_id}")
def vacancy(job_id: UUID, actor: Actor, db: DB):
    owner = candidate(db, actor)
    job = record(db, owner, job_id)
    jd = saved_description(db, owner, job)
    family = sa.select(vacancies.c.id).where(
        scope(vacancies, owner),
        sa.or_(vacancies.c.id == job.id, vacancies.c.merged_into == job.id),
    )
    sources = paged(
        db,
        sa.select(listings)
        .where(
            scope(listings, owner),
            listings.c.job_id == job.id,
        )
        .order_by(listings.c.created_at),
        100,
        0,
    )
    history = paged(
        db,
        sa.select(job_events)
        .where(
            scope(job_events, owner),
            job_events.c.job_id.in_(family),
        )
        .order_by(job_events.c.created_at.desc(), job_events.c.id),
        100,
        0,
    )
    versions = paged(
        db,
        sa.select(
            descriptions.c.id,
            descriptions.c.created_at,
            descriptions.c.metadata,
            descriptions.c.checksum,
        )
        .where(
            scope(descriptions, owner),
            sa.or_(
                descriptions.c.job_id.in_(family),
                descriptions.c.listing_id.in_(
                    sa.select(listings.c.id).where(listings.c.job_id == job.id)
                ),
            ),
        )
        .order_by(
            descriptions.c.created_at.desc(),
            descriptions.c.id,
        ),
        100,
        0,
    )
    from app.agent_policy import permits
    from app.assessment_store import view

    assessment = view(db, owner, job)
    if assessment["current"] and assessment["decision"]["result"].get("error"):
        assessment["state"] = "assessment_failed"
    application = application_states(db, owner, [job.id]).get(job.id)
    info = enrichment.states(db, owner, [job]).get(job.id, {})
    return {
        **vacancy_view(job),
        "candidate_status": candidate_status(
            job,
            assessment,
            processing_jobs(db, owner).get(str(job.id)),
            info.get("state"),
            application,
        ),
        "execution": application,
        "automatic_retrieval": bool(info and permits(db, owner, "discovery")),
        "enrichment": {
            k: v
            for k, v in info.items()
            if k in {"state", "reason", "links", "shared", "search", "retry"}
        },
        "description": dict(jd) if jd else None,
        "sources": sources,
        "history": history,
        "versions": versions,
        "assessment_inputs": stage_inputs(db, owner, job, jd),
        "threshold": configuration(db, owner, "professional-threshold")["minimum"],
    }


@router.get("/jobs/{job_id}/versions/{version_id}")
def read_version(job_id: UUID, version_id: UUID, actor: Actor, db: DB):
    owner = candidate(db, actor)
    record(db, owner, job_id)
    row = (
        db.execute(
            sa.select(descriptions)
            .join(
                vacancies,
                vacancies.c.id == descriptions.c.job_id,
            )
            .where(
                scope(descriptions, owner),
                descriptions.c.id == version_id,
                sa.or_(
                    vacancies.c.id == job_id,
                    vacancies.c.merged_into == job_id,
                    descriptions.c.listing_id.in_(
                        sa.select(listings.c.id).where(listings.c.job_id == job_id)
                    ),
                ),
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Job description version not found")
    return dict(row)


@router.post("/jobs/{job_id}/separate")
def separate(job_id: UUID, data: Separation, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    job = record(db, owner, job_id)
    source = (
        db.execute(
            sa.select(listings).where(
                scope(listings, owner),
                listings.c.id == data.listing_id,
                listings.c.job_id == job.id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if not source:
        raise HTTPException(404, "Listing not found")
    if (
        db.scalar(
            sa.select(sa.func.count()).select_from(listings).where(listings.c.job_id == job.id)
        )
        < 2
    ):
        raise HTTPException(409, "A vacancy must retain at least one source listing")
    detail = dict(source.details)
    jt = (
        db.execute(
            sa.select(descriptions)
            .where(
                scope(descriptions, owner),
                descriptions.c.listing_id == source.id,
            )
            .order_by(descriptions.c.created_at.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    copied = {"jd_id": str(jt.id)} if jt else {}
    state = (
        "requires_review"
        if job.state in {"applied", "requires_review"}
        else ("pending_assessment" if jt and jt.metadata["complete"] else "details_pending")
    )
    new = db.scalar(
        vacancies.insert()
        .values(
            candidate_id=owner,
            details=detail,
            employer_key=(detail.get("employer") or "").casefold(),
            state=state,
            decision=copied,
            created_at=source.created_at,
            last_seen_at=source.last_seen_at,
        )
        .returning(vacancies.c.id)
    )
    db.execute(listings.update().where(listings.c.id == source.id).values(job_id=new))
    selected = saved_description(db, owner, job)
    if selected and selected.listing_id == source.id:
        replacement = (
            db.execute(
                sa.select(descriptions)
                .join(
                    listings,
                    descriptions.c.listing_id == listings.c.id,
                )
                .where(listings.c.job_id == job.id)
                .order_by(
                    descriptions.c.created_at.desc(),
                )
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        new_decision = {**job.decision, "jd_id": str(replacement.id) if replacement else None}
        new_state = job.state
        if new_state == "pending_assessment" and not (
            replacement and replacement.metadata["complete"]
        ):
            new_state = "details_pending"
        db.execute(
            vacancies.update()
            .where(vacancies.c.id == job.id)
            .values(
                decision=new_decision,
                state=new_state,
            )
        )
    for target, related in ((job.id, new), (new, job.id)):
        event(
            db,
            owner,
            target,
            "listing_separated",
            {"related_job_id": str(related), "listing_id": str(source.id)},
        )
    audit(db, request.state.correlation, "job.listing_separated", "vacancy", actor, job.id)
    return {"id": new}


class AppliedHistory(Reason):
    applied_on: date
    notes: str | None = None


@router.post("/jobs/{job_id}/applied")
def mark_previously_applied(
    job_id: UUID, data: AppliedHistory, request: Request, actor: Actor, db: DB
):
    owner = candidate(db, actor, lock=True)
    job = record(db, owner, job_id)
    application = {
        "applied_on": data.applied_on.isoformat(),
        "outcome": "submitted",
        "notes": data.notes,
    }
    if data.applied_on > now().date() or (data.notes and len(data.notes) > 2500):
        raise HTTPException(422, "Use a past application date and at most 2500 note characters")
    db.execute(
        vacancies.update()
        .where(vacancies.c.id == job_id)
        .values(
            state="applied",
            decision={**job.decision, "application": application},
        )
    )
    event(db, owner, job_id, "previous_application_imported", application)
    audit(
        db, request.state.correlation, "job.previous_application_imported", "vacancy", actor, job_id
    )
    return {"id": job_id, "state": "applied"}


@router.post("/jobs/{job_id}/edit")
def edit_job(job_id: UUID, data: Posting, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    job = record(db, owner, job_id)
    source = (
        db.execute(
            sa.select(listings)
            .where(
                scope(listings, owner),
                listings.c.job_id == job_id,
            )
            .order_by(listings.c.created_at, listings.c.id)
            .limit(1)
        )
        .mappings()
        .one()
    )
    original_identity = {
        key: source.details.get(key) for key in ("source_url", "external_id", "board", "ats")
    }
    posting = Posting.model_validate(
        {
            **source.details,
            **{k: v for k, v in job.details.items() if k in Posting.model_fields and v is not None},
            **data.model_dump(exclude_unset=True),
            **(
                {"description_status": None}
                if data.description and "description_status" not in data.model_fields_set
                else {}
            ),
            **original_identity,
            "source": source.source,
        }
    )
    result = persist(db, owner, posting, "manual", listing_override=source)
    event(db, owner, job_id, "manually_edited")
    audit(db, request.state.correlation, "job.edited", "vacancy", actor, job_id)
    return result


class RetryVacancies(Strict):
    jobs: list[UUID] = Field(min_length=1, max_length=10)


@router.post("/jobs/retry-incomplete", status_code=202)
def retry_incomplete(request: Request, actor: Actor, data: RetryVacancies | None = None):
    rate_limit(f"discovery-run:{actor.user_id}", 30, 3600)
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        rows = (
            db.execute(
                sa.select(vacancies)
                .where(
                    scope(vacancies, owner),
                    vacancies.c.merged_into.is_(None),
                    vacancies.c.state == "details_pending",
                    vacancies.c.id.in_(data.jobs) if data else sa.true(),
                )
                .order_by(vacancies.c.last_seen_at.desc(), vacancies.c.id)
                .limit(100)
            )
            .mappings()
            .all()
        )
        states = enrichment.states(db, owner, rows)
        batch = sorted(
            ((i, s) for i, s in states.items() if s["target"] and s["state"] != "retrieving"),
            key=lambda pair: pair[1]["attempt"],
        )
        if not batch:
            raise HTTPException(409, "No available vacancies to retry")
        first = batch[0][1]["target"]
        selected = [(i, s) for i, s in batch if s["target"]["grant"] == first["grant"]][
            : first.get("batch_size", 10)
        ]
        execution = enqueue(
            db,
            actor,
            owner,
            request.state.correlation,
            target={**first, "batch": [s["target"] for _, s in selected]},
        )
        for i, s in selected:
            event(
                db,
                owner,
                i,
                "enrichment",
                {"key": s["key"], "attempt": s["attempt"] + 1, "feed": s["target"].get("feed")},
                execution,
            )
    if not publish(execution) and not config.scheduler_enabled:
        with engine.begin() as db:
            db.execute(
                runs.update()
                .where(runs.c.id == execution, runs.c.status == "queued")
                .values(status="failed", completed_at=now())
            )
        raise HTTPException(503, "The task broker is unavailable")
    return {"id": execution, "count": len(selected)}


@router.post("/jobs/{job_id}/refresh", status_code=202)
def refresh_vacancy(job_id: UUID, request: Request, actor: Actor):
    rate_limit(f"discovery-run:{actor.user_id}", 30, 3600)
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True)
        job = record(db, owner, job_id)
        info = enrichment.states(db, owner, [job]).get(job_id)
        target = info["target"] if info else enrichment.targets(db, owner, [job_id]).get(job_id)
        if info and info["state"] == "retrieving":
            raise HTTPException(409, info["reason"])
        if not target:
            raise HTTPException(
                409,
                "Refresh requires a configured employer feed. You can paste an updated description.",
            )
        execution = (
            enrichment.queue(db, actor, owner, job, request.state.correlation, info, "manual")
            if info
            else enqueue(db, actor, owner, request.state.correlation, target=target)
        )
    if not publish(execution) and not config.scheduler_enabled:
        with engine.begin() as db:
            db.execute(
                runs.update()
                .where(runs.c.id == execution, runs.c.status == "queued")
                .values(
                    status="failed",
                    completed_at=now(),
                    error_summary="The task broker is unavailable",
                )
            )
        raise HTTPException(503, "The task broker is unavailable")
    return {"id": execution, "status": "queued"}


@router.post("/jobs/{job_id}/{action}")
def job_action(job_id: UUID, action: str, data: Reason, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    row = record(db, owner, job_id)
    if action not in {"skip", "restore", "request-assessment"}:
        raise HTTPException(404, "Unknown vacancy action")
    if row.state in {"applied", "requires_review"}:
        raise HTTPException(
            409, "This vacancy is protected by application or duplicate review history"
        )
    jd = saved_description(db, owner, row)
    state = "pending_assessment" if jd and jd.metadata["complete"] else "details_pending"
    if action == "request-assessment" and (
        state != "pending_assessment"
        or effective_availability(row) in {"closed", "expired", "removed"}
    ):
        raise HTTPException(409, "An available vacancy with a complete description is required")
    if action == "skip":
        state = "skipped_manual"
    db.execute(
        vacancies.update()
        .where(vacancies.c.id == row.id)
        .values(
            state=state,
            decision={**row.decision, "reason": data.reason or None},
        )
    )
    event(db, owner, row.id, action.replace("-", "_"), {"reason": data.reason})
    audit(db, request.state.correlation, f"job.{action}", "vacancy", actor, row.id)
    return {"id": row.id, "status": state}


@router.get("/vacancy-search")
def search_settings(actor: Actor, db: DB):
    return vacancy_search.settings(db, candidate(db, actor))


@router.post("/vacancy-search")
def configure_search(data: vacancy_search.Preferences, request: Request, actor: Actor):
    from app.candidate_jobs import BudgetError
    from app.vacancy_resolution import MESSAGES, policy

    if data.enabled:
        rate_limit(f"search-test:{actor.user_id}", 12, 3600)
    with engine.begin() as db:
        owner = candidate(db, actor, lock=True, create=True)
        state = vacancy_search.settings(db, owner)
        value = {"preferences": data.model_dump(), "since": now().isoformat()}
        if data.enabled:
            if data.model not in state["models"] or not policy(data):
                raise HTTPException(
                    409, "Connect your own OpenAI model and enable approved sources."
                )
            rate = vacancy_search.rates(db, owner, data.model)
            if not rate:
                raise HTTPException(409, "Ask the administrator to confirm tool and model pricing.")
            run = db.scalar(
                runs.insert()
                .values(
                    workspace_id=actor.workspace_id,
                    user_id=actor.user_id,
                    run_type="vacancy-search",
                    status="running",
                    trigger_type="manual",
                    correlation_id=request.state.correlation,
                    started_at=now(),
                )
                .returning(runs.c.id)
            )
            try:
                reservation = vacancy_search.reserve(db, owner, data, run)
            except BudgetError as exc:
                raise HTTPException(409, str(exc)) from None
            _, error, update = vacancy_search.request(
                reservation, data.model, "OpenAI careers jobs", ["openai.com"], 15
            )
            db.execute(update)
            db.execute(
                runs.update()
                .where(runs.c.id == run)
                .values(status="failed" if error else "succeeded", completed_at=now())
            )
            value.update(
                binding=fingerprint(
                    [personal_ai.selection(db, owner).value["revision"], data.model, rate]
                ),
                error=MESSAGES.get(error),
            )
            if error:
                value["preferences"]["enabled"] = False
        version(db, owner, vacancy_search.DOMAIN, value)
        audit(
            db,
            request.state.correlation,
            "vacancy_search.settings",
            "candidate",
            actor,
            owner,
            {"enabled": value["preferences"]["enabled"]},
        )
        return vacancy_search.settings(db, owner)
