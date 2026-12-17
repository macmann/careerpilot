"""Calendar-period candidate outcomes. Only completed business events enter this feed."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Query

from app.application_models import application_events, applications
from app.assessment_models import decisions
from app.candidate import candidate, scope
from app.db import now
from app.job_models import vacancies
from app.recruitment_models import events
from app.resources import read_settings
from app.security import DB, Actor

router = APIRouter(prefix="/agent")
KINDS = ("discovered", "qualified", "prepared", "submitted", "interviews")


def period_start(instant, zone, days):
    date = instant.astimezone(ZoneInfo(zone)).date() - timedelta(days=days - 1)
    return datetime.combine(date, time.min, ZoneInfo(zone))


@router.get("/outcomes")
def outcomes(actor: Actor, db: DB, days: int = Query(7, ge=1, le=30)):
    owner = candidate(db, actor)
    zone = read_settings(db, actor).timezone
    end = now()
    start = period_start(end, zone, days)
    job = vacancies.c
    app = applications.c
    fixture = applications.alias("controlled")
    controlled = sa.exists().where(
        scope(fixture, owner),
        fixture.c.job_id == job.id,
        fixture.c.manifest["destination"]["provider"].as_string().in_(("fixture", "synthetic")),
    )
    visible = scope(vacancies, owner), job.merged_into.is_(None), ~controlled
    real = (
        scope(applications, owner),
        app.manifest["destination"]["provider"].as_string().is_distinct_from("fixture"),
    )
    joined = vacancies.join(applications, app.job_id == job.id)

    def event(kind, source, stamp, key, *filters):
        return (
            sa.select(
                sa.literal(kind).label("kind"), job.id.label("job"), sa.func.min(stamp).label("at")
            )
            .select_from(source)
            .where(*visible, *filters, stamp >= start, stamp <= end)
            .group_by(job.id, key)
        )

    # Group before combining so repeated approvals and invitations cannot inflate counts.
    stream = sa.union_all(
        event("discovered", vacancies, job.created_at, job.id),
        event(
            "qualified",
            vacancies.join(decisions, decisions.c.job_id == job.id),
            decisions.c.created_at,
            job.id,
            scope(decisions, owner),
            decisions.c.outcome == "qualified",
        ),
        event(
            "prepared",
            joined.join(application_events, application_events.c.application_id == app.id),
            application_events.c.created_at,
            app.id,
            *real,
            scope(application_events, owner),
            application_events.c.event == "prepared",
        ),
        event("submitted", joined, app.finished_at, app.id, *real, app.state == "submitted"),
        event(
            "interviews",
            joined.join(events, events.c.application_id == app.id),
            events.c.occurred_at,
            app.id,
            *real,
            scope(events, owner),
            events.c.association.in_(("matched", "manual")),
            events.c.category == "interview_invited",
        ),
    ).cte("outcomes")
    # Count and sample from the same statement snapshot, including the empty period.
    totals = sa.select(
        *(sa.func.count().filter(stream.c.kind == k).label(k) for k in KINDS)
    ).subquery()
    recent = (
        sa.select(stream)
        .order_by(stream.c.at.desc(), stream.c.job, stream.c.kind)
        .limit(6)
        .subquery()
    )
    rows = (
        db.execute(
            sa.select(
                totals,
                recent,
                job.details["title"].as_string().label("title"),
                job.details["employer"].as_string().label("employer"),
            )
            .select_from(
                totals.outerjoin(recent, sa.true()).outerjoin(vacancies, job.id == recent.c.job)
            )
            .order_by(recent.c.at.desc(), recent.c.job, recent.c.kind)
        )
        .mappings()
        .all()
    )
    return {
        "timezone": zone,
        "start": start,
        "end": end,
        "counts": {k: rows[0][k] for k in KINDS},
        "activity": [
            {k: row[k] for k in ("kind", "at", "job", "title", "employer")}
            for row in rows
            if row.kind
        ],
    }
