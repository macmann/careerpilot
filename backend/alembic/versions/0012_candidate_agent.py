"""Persist candidate agent policy and workflow stage reservations."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0012_candidate_agent"
down_revision = "0011_browser_preparation"
branch_labels = None
depends_on = None


def owned_fields():
    return (
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "candidate_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("candidate_profiles.id"),
            nullable=False,
        ),
    )


def created():
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def upgrade():
    op.create_table(
        "candidate_agents",
        *owned_fields(),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("policy", postgresql.JSONB(), nullable=False),
        sa.Column("next_discovery_at", sa.DateTime(timezone=True)),
        sa.Column("next_tick_at", sa.DateTime(timezone=True)),
        created(),
    )
    op.create_index("ix_candidate_agents_candidate_id", "candidate_agents", ["candidate_id"])
    op.create_index("ix_candidate_agents_owner", "candidate_agents", ["candidate_id"], unique=True)
    op.create_table(
        "candidate_workflow_stages",
        *owned_fields(),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_vacancies.id"),
            nullable=False,
        ),
        sa.Column("stage", sa.String(24), nullable=False),
        sa.Column("input_key", sa.String(64), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("execution_runs.id")),
        sa.Column(
            "application_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("application_executions.id"),
        ),
        created(),
    )
    op.create_index(
        "ix_candidate_workflow_stages_candidate_id", "candidate_workflow_stages", ["candidate_id"]
    )
    op.create_index(
        "ix_candidate_workflow_identity",
        "candidate_workflow_stages",
        ["candidate_id", "job_id", "stage", "input_key"],
        unique=True,
    )
    op.create_index(
        "ix_candidate_workflow_usage", "candidate_workflow_stages", ["candidate_id", "created_at"]
    )
    op.create_index(
        "ix_candidate_workflow_application", "candidate_workflow_stages", ["application_id"]
    )


def downgrade():
    op.drop_table("candidate_workflow_stages")
    op.drop_table("candidate_agents")
