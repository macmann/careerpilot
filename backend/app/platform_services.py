"""Shared configuration and allowances. Candidate-owned records remain in their existing stores."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from app.models import (
    memberships,
    platform_allowances,
    platform_configuration,
    profiles,
    users,
    workspaces,
)
from app.qa_models import qa_runs

AI_DOMAINS = frozenset(
    {"ai-provider", "ai-routing", "ai-budgets", "ai-connection", "ai-key-revision"}
)
PLATFORM_DOMAINS = AI_DOMAINS | {"adaptive-browser"}
PLATFORM_AI_LOCK = 913781031


def shared(db, domain):
    return (
        db.execute(
            sa.select(platform_configuration).where(platform_configuration.c.domain == domain)
        )
        .mappings()
        .one_or_none()
    )


def save_shared(db, domain, value, secret=None):
    insert_row = insert(platform_configuration).values(
        domain=domain,
        version=1,
        value=value,
        encrypted_secret=secret,
    )
    db.execute(
        insert_row.on_conflict_do_update(
            index_elements=[platform_configuration.c.domain],
            set_={
                "version": platform_configuration.c.version + 1,
                "value": value,
                "encrypted_secret": secret,
            },
        )
    )


def lock_ai(db):
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(PLATFORM_AI_LOCK)))


def allowances_for(db, user_id):
    return (
        db.scalar(
            sa.select(platform_allowances.c.value).where(platform_allowances.c.user_id == user_id)
        )
        or {}
    )


def effective_ai_allowance(db, user_id, budget):
    values = allowances_for(db, user_id)
    for field in ("daily_usd", "monthly_usd", "daily_requests"):
        if values.get(field) is None:
            values[field] = budget.get(f"candidate_{field}")
    return values


def active_service_account(db, candidate_id, *, allow_qa=False):
    query = (
        sa.select(sa.literal(True))
        .select_from(
            profiles.join(users, profiles.c.owner_user_id == users.c.id)
            .join(workspaces, workspaces.c.id == profiles.c.workspace_id)
            .join(
                memberships,
                sa.and_(
                    memberships.c.workspace_id == profiles.c.workspace_id,
                    memberships.c.user_id == profiles.c.owner_user_id,
                ),
            )
        )
        .where(
            profiles.c.id == candidate_id,
            profiles.c.status == "active",
            users.c.status == "active",
            users.c.must_change_password.is_(False),
            workspaces.c.status == "active",
        )
    )
    if not allow_qa:
        query = query.where(
            ~sa.exists(
                sa.select(qa_runs.c.id).where(
                    qa_runs.c.test_workspace_id == profiles.c.workspace_id,
                )
            )
        )
    return bool(db.scalar(query))
