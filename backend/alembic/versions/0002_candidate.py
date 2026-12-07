"""Add candidate knowledge, CV history, configuration and AI accounting."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0002_candidate"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "candidate_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("domain", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "domain", "version"),
    )
    op.create_index(
        op.f("ix_candidate_versions_candidate_id"),
        "candidate_versions",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "master_cv_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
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
            ["file_id"],
            ["stored_files.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("file_id"),
    )
    op.create_index(
        op.f("ix_master_cv_versions_candidate_id"),
        "master_cv_versions",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        "ux_master_cv_active",
        "master_cv_versions",
        ["candidate_id"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.create_table(
        "candidate_ai_usage",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("task", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("usage", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("estimated_cost", sa.Numeric(precision=14, scale=8), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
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
    )
    op.create_index(
        op.f("ix_candidate_ai_usage_candidate_id"),
        "candidate_ai_usage",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "candidate_facts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("section", sa.String(length=40), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("cv_id", sa.Uuid(), nullable=True),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            ["cv_id"],
            ["master_cv_versions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["execution_runs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_candidate_facts_candidate_id"), "candidate_facts", ["candidate_id"], unique=False
    )
    op.create_table(
        "candidate_jobs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("cv_id", sa.Uuid(), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            ["cv_id"],
            ["master_cv_versions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["execution_runs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("execution_id"),
    )
    op.create_index(
        op.f("ix_candidate_jobs_candidate_id"), "candidate_jobs", ["candidate_id"], unique=False
    )
    op.create_index(
        op.f("ix_candidate_jobs_fingerprint"), "candidate_jobs", ["fingerprint"], unique=False
    )


def downgrade():
    op.drop_index(op.f("ix_candidate_jobs_fingerprint"), table_name="candidate_jobs")
    op.drop_index(op.f("ix_candidate_jobs_candidate_id"), table_name="candidate_jobs")
    op.drop_table("candidate_jobs")
    op.drop_index(op.f("ix_candidate_facts_candidate_id"), table_name="candidate_facts")
    op.drop_table("candidate_facts")
    op.drop_index(op.f("ix_candidate_ai_usage_candidate_id"), table_name="candidate_ai_usage")
    op.drop_table("candidate_ai_usage")
    op.drop_index(
        "ux_master_cv_active", table_name="master_cv_versions", postgresql_where=sa.text("active")
    )
    op.drop_index(op.f("ix_master_cv_versions_candidate_id"), table_name="master_cv_versions")
    op.drop_table("master_cv_versions")
    op.drop_index(op.f("ix_candidate_versions_candidate_id"), table_name="candidate_versions")
    op.drop_table("candidate_versions")
