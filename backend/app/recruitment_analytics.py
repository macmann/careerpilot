"""Cohort counts use confirmed applications as their denominator."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from app.application_models import applications
from app.candidate import scope
from app.db import now
from app.recruitment_models import events, telegram

INTERVIEW = {
    "interview_invited",
    "interview_confirmed",
    "interview_rescheduled",
    "interview_completed",
}


def cohort(db, owner, start, end, fixture=False):
    provider = applications.c.manifest["destination"]["provider"].as_string()
    submitted = (
        sa.select(applications.c.id, applications.c.finished_at)
        .where(
            scope(applications, owner),
            applications.c.state == "submitted",
            applications.c.finished_at >= start,
            applications.c.finished_at < end,
            (provider == "fixture") if fixture else provider.is_distinct_from("fixture"),
        )
        .cte("submitted_cohort")
    )
    count = db.scalar(sa.select(sa.func.count()).select_from(submitted))
    lifecycle = db.execute(
        sa.select(
            events.c.application_id,
            events.c.category,
            events.c.occurred_at,
            submitted.c.finished_at,
        )
        .join(submitted, submitted.c.id == events.c.application_id)
        .where(
            scope(events, owner),
            events.c.association.in_(("matched", "manual")),
            sa.or_(events.c.occurred_at.is_(None), events.c.occurred_at >= submitted.c.finished_at),
        )
    ).all()
    interviewed = {item.application_id for item in lifecycle if item.category in INTERVIEW}
    offered = {
        item.application_id
        for item in lifecycle
        if item.category in {"offer", "offer_accepted", "offer_declined"}
    }
    rejected = {item.application_id for item in lifecycle if item.category == "rejected"}
    responded = {
        item.application_id for item in lifecycle if item.category not in {"review", "unrelated"}
    }
    first = {}
    for item in lifecycle:
        if item.occurred_at and item.category not in {"review", "unrelated"}:
            elapsed = (item.occurred_at - item.finished_at).total_seconds() / 3600
            first[item.application_id] = min(first.get(item.application_id, elapsed), elapsed)
    return {
        "submitted": count,
        "responses": len(responded),
        "interviews": len(interviewed),
        "offers": len(offered),
        "rejections": len(rejected),
        "interview_rate": len(interviewed) / count if count else None,
        "offer_rate": len(offered) / count if count else None,
        "rejection_rate": len(rejected) / count if count else None,
        "response_rate": len(responded) / count if count else None,
        "mean_first_response_hours": round(sum(first.values()) / len(first), 1) if first else None,
        "response_time_sample": len(first),
    }


def attribution(db, owner, start, end):
    from app.integration_models import usage
    from app.job_models import listings
    from app.models import ai_usage

    original = (
        sa.select(listings.c.source)
        .where(
            scope(listings, owner),
            listings.c.job_id == applications.c.job_id,
            listings.c.created_at <= applications.c.finished_at,
        )
        .order_by(listings.c.created_at, listings.c.id)
        .limit(1)
        .correlate(applications)
        .scalar_subquery()
    )
    source = sa.func.coalesce(original, "unknown")
    is_fixture = sa.func.coalesce(
        applications.c.manifest["destination"]["provider"].as_string() == "fixture", False
    )
    sources = (
        db.execute(
            sa.select(
                source.label("source"),
                is_fixture.label("fixture"),
                sa.func.count().label("confirmed"),
            )
            .where(
                scope(applications, owner),
                applications.c.state == "submitted",
                applications.c.finished_at >= start,
                applications.c.finished_at < end,
            )
            .group_by(source, is_fixture)
            .order_by(is_fixture, source)
        )
        .mappings()
        .all()
    )
    costs = []
    for table, domain, name, amount in (
        (ai_usage, "AI", ai_usage.c.task, ai_usage.c.estimated_cost),
        (usage, "Integration", usage.c.operation, usage.c.estimated_usd),
    ):
        rows = db.execute(
            sa.select(
                name.label("operation"),
                sa.func.count().label("requests"),
                sa.func.count().filter(amount.is_(None)).label("unknown"),
                sa.func.sum(amount).label("estimate"),
            )
            .where(
                scope(table, owner),
                table.c.created_at >= start,
                table.c.created_at < end,
            )
            .group_by(name)
            .order_by(name)
        ).mappings()
        costs.extend({"domain": domain, **dict(row)} for row in rows)
    return {"sources": [dict(row) for row in sources], "costs": costs}


def queue_summaries(db):
    from app.telegram_delivery import enqueue

    for connection in db.execute(
        sa.select(telegram)
        .where(
            telegram.c.chat_id.is_not(None),
            telegram.c.preferences["enabled"].as_boolean(),
            sa.or_(
                telegram.c.preferences["daily"].as_boolean(),
                telegram.c.preferences["weekly"].as_boolean(),
            ),
        )
        .limit(100)
    ).mappings():
        zone = ZoneInfo(connection.preferences.get("timezone", "Europe/Berlin"))
        local = now().astimezone(zone)
        if local.hour < 8:
            continue
        today = local.date()
        for category, interval, boundary in (
            ("daily", 1, today),
            ("weekly", 7, today - timedelta(days=today.weekday())),
        ):
            if not connection.preferences.get(category):
                continue
            end = datetime.combine(boundary, time.min, tzinfo=zone)
            start = datetime.combine(boundary - timedelta(days=interval), time.min, tzinfo=zone)
            if connection.created_at >= end:
                continue
            # Reserve the digest identity before repeating its underlying aggregate query.
            from app.recruitment_models import notifications

            identity = f"{category}:{boundary.isoformat()}"
            exists = db.scalar(
                sa.select(
                    sa.exists().where(
                        notifications.c.connection_id == connection.id,
                        notifications.c.identity == identity,
                    )
                )
            )
            if exists:
                continue
            figures = cohort(db, connection.candidate_id, start, end)
            # Recruitment updates received during the period are distinct from cohort milestones.
            updates = db.scalar(
                sa.select(sa.func.count())
                .select_from(events)
                .where(
                    scope(events, connection.candidate_id),
                    events.c.category.not_in(("unrelated", "review")),
                    events.c.association.in_(("matched", "manual")),
                    events.c.occurred_at >= start,
                    events.c.occurred_at < end,
                    sa.exists().where(
                        applications.c.id == events.c.application_id,
                        applications.c.manifest["destination"]["provider"]
                        .as_string()
                        .is_distinct_from("fixture"),
                    ),
                )
            )
            enqueue(
                db,
                connection.candidate_id,
                identity,
                category,
                f"JobRovo {category} summary: {figures['submitted']} confirmed applications and {updates} linked recruitment updates. Sign in for details.",
            )
