"""Add candidate assessment artifacts and decision history."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0004_assessment"
down_revision = "0003_discovery"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "assessment_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("report", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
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
            ["execution_id"],
            ["execution_runs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("execution_id"),
    )
    op.create_index(
        op.f("ix_assessment_runs_candidate_id"), "assessment_runs", ["candidate_id"], unique=False
    )
    op.create_table(
        "assessment_artifacts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("jd_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=40), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            ["execution_id"],
            ["execution_runs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["jd_id"],
            ["job_description_versions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assessment_artifacts_cache",
        "assessment_artifacts",
        ["candidate_id", "stage", "fingerprint"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assessment_artifacts_candidate_id"),
        "assessment_artifacts",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assessment_artifacts_job_id"), "assessment_artifacts", ["job_id"], unique=False
    )
    op.create_table(
        "assessment_decisions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("jd_id", sa.Uuid(), nullable=True),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=40), nullable=False),
        sa.Column("inputs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            ["execution_id"],
            ["execution_runs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["jd_id"],
            ["job_description_versions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "job_id", "fingerprint"),
    )
    op.create_index(
        op.f("ix_assessment_decisions_candidate_id"),
        "assessment_decisions",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assessment_decisions_job_id"), "assessment_decisions", ["job_id"], unique=False
    )
    op.create_table(
        "assessment_reviews",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("resolution", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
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
            ["decision_id"],
            ["assessment_decisions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("decision_id"),
    )
    op.create_index(
        op.f("ix_assessment_reviews_candidate_id"),
        "assessment_reviews",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assessment_reviews_job_id"), "assessment_reviews", ["job_id"], unique=False
    )


def downgrade():
    op.drop_index(op.f("ix_assessment_reviews_job_id"), table_name="assessment_reviews")
    op.drop_index(op.f("ix_assessment_reviews_candidate_id"), table_name="assessment_reviews")
    op.drop_table("assessment_reviews")
    op.drop_index(op.f("ix_assessment_decisions_job_id"), table_name="assessment_decisions")
    op.drop_index(op.f("ix_assessment_decisions_candidate_id"), table_name="assessment_decisions")
    op.drop_table("assessment_decisions")
    op.drop_index(op.f("ix_assessment_artifacts_job_id"), table_name="assessment_artifacts")
    op.drop_index(op.f("ix_assessment_artifacts_candidate_id"), table_name="assessment_artifacts")
    op.drop_index("ix_assessment_artifacts_cache", table_name="assessment_artifacts")
    op.drop_table("assessment_artifacts")
    op.drop_index(op.f("ix_assessment_runs_candidate_id"), table_name="assessment_runs")
    op.drop_table("assessment_runs")
