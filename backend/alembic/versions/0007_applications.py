"""Add application executions and audit evidence."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0007_applications"
down_revision = "0006_documents"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "application_executions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("package_id", sa.Uuid(), nullable=False),
        sa.Column("destination_key", sa.String(length=64), nullable=False),
        sa.Column("manifest_key", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("approval", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("receipt", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.ForeignKeyConstraint(
            ["package_id"],
            ["application_document_packages.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_application_executions_candidate_id"),
        "application_executions",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_executions_job_id"), "application_executions", ["job_id"], unique=False
    )
    op.create_index(
        "ix_application_live_destination",
        "application_executions",
        ["candidate_id", "destination_key"],
        unique=True,
        postgresql_where=sa.text("state != 'cancelled'"),
    )
    op.create_index(
        "ix_application_live_vacancy",
        "application_executions",
        ["candidate_id", "job_id"],
        unique=True,
        postgresql_where=sa.text("state != 'cancelled'"),
    )
    op.create_table(
        "application_execution_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("event", sa.String(length=32), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application_executions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate_profiles.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_application_execution_events_application_id"),
        "application_execution_events",
        ["application_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_execution_events_candidate_id"),
        "application_execution_events",
        ["candidate_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        op.f("ix_application_execution_events_candidate_id"),
        table_name="application_execution_events",
    )
    op.drop_index(
        op.f("ix_application_execution_events_application_id"),
        table_name="application_execution_events",
    )
    op.drop_table("application_execution_events")
    op.drop_index(
        "ix_application_live_vacancy",
        table_name="application_executions",
        postgresql_where=sa.text("state != 'cancelled'"),
    )
    op.drop_index(
        "ix_application_live_destination",
        table_name="application_executions",
        postgresql_where=sa.text("state != 'cancelled'"),
    )
    op.drop_index(op.f("ix_application_executions_job_id"), table_name="application_executions")
    op.drop_index(
        op.f("ix_application_executions_candidate_id"), table_name="application_executions"
    )
    op.drop_table("application_executions")
