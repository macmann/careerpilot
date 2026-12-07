"""Add candidate vacancy and discovery history."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0003_discovery"
down_revision = "0002_candidate"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "job_import_records",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "kind", "checksum"),
    )
    op.create_index(
        op.f("ix_job_import_records_candidate_id"),
        "job_import_records",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "job_search_queries",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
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
    )
    op.create_index(
        op.f("ix_job_search_queries_candidate_id"),
        "job_search_queries",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "job_vacancies",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("employer_key", sa.String(length=250), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("decision", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("merged_into", sa.Uuid(), nullable=True),
        sa.Column(
            "last_seen_at",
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
            ["merged_into"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_job_vacancies_candidate_id"), "job_vacancies", ["candidate_id"], unique=False
    )
    op.create_index(
        op.f("ix_job_vacancies_employer_key"), "job_vacancies", ["employer_key"], unique=False
    )
    op.create_index(
        op.f("ix_job_vacancies_merged_into"), "job_vacancies", ["merged_into"], unique=False
    )
    op.create_index(op.f("ix_job_vacancies_state"), "job_vacancies", ["state"], unique=False)
    op.create_table(
        "job_discovery_runs",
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
        op.f("ix_job_discovery_runs_candidate_id"),
        "job_discovery_runs",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "job_duplicate_candidates",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("left_id", sa.Uuid(), nullable=False),
        sa.Column("right_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            ["left_id"],
            ["job_vacancies.id"],
        ),
        sa.ForeignKeyConstraint(
            ["right_id"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "left_id", "right_id"),
    )
    op.create_index(
        op.f("ix_job_duplicate_candidates_candidate_id"),
        "job_duplicate_candidates",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_job_duplicate_candidates_left_id"),
        "job_duplicate_candidates",
        ["left_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_job_duplicate_candidates_right_id"),
        "job_duplicate_candidates",
        ["right_id"],
        unique=False,
    )
    op.create_table(
        "job_processing_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("event", sa.String(length=40), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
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
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_job_processing_events_candidate_id"),
        "job_processing_events",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_job_processing_events_execution_id"),
        "job_processing_events",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_job_processing_events_job_id"), "job_processing_events", ["job_id"], unique=False
    )
    op.create_table(
        "job_source_listings",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("identity", sa.String(length=64), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "last_seen_at",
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
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "source", "identity"),
    )
    op.create_index(
        op.f("ix_job_source_listings_candidate_id"),
        "job_source_listings",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_job_source_listings_job_id"), "job_source_listings", ["job_id"], unique=False
    )
    op.create_table(
        "job_description_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("listing_id", sa.Uuid(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("original", sa.Text(), nullable=False),
        sa.Column("normalized", sa.Text(), nullable=False),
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
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.ForeignKeyConstraint(
            ["listing_id"],
            ["job_source_listings.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_job_description_versions_candidate_id"),
        "job_description_versions",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_job_description_versions_job_id"),
        "job_description_versions",
        ["job_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(op.f("ix_job_description_versions_job_id"), table_name="job_description_versions")
    op.drop_index(
        op.f("ix_job_description_versions_candidate_id"), table_name="job_description_versions"
    )
    op.drop_table("job_description_versions")
    op.drop_index(op.f("ix_job_source_listings_job_id"), table_name="job_source_listings")
    op.drop_index(op.f("ix_job_source_listings_candidate_id"), table_name="job_source_listings")
    op.drop_table("job_source_listings")
    op.drop_index(op.f("ix_job_processing_events_job_id"), table_name="job_processing_events")
    op.drop_index(op.f("ix_job_processing_events_execution_id"), table_name="job_processing_events")
    op.drop_index(op.f("ix_job_processing_events_candidate_id"), table_name="job_processing_events")
    op.drop_table("job_processing_events")
    op.drop_index(
        op.f("ix_job_duplicate_candidates_right_id"), table_name="job_duplicate_candidates"
    )
    op.drop_index(
        op.f("ix_job_duplicate_candidates_left_id"), table_name="job_duplicate_candidates"
    )
    op.drop_index(
        op.f("ix_job_duplicate_candidates_candidate_id"), table_name="job_duplicate_candidates"
    )
    op.drop_table("job_duplicate_candidates")
    op.drop_index(op.f("ix_job_discovery_runs_candidate_id"), table_name="job_discovery_runs")
    op.drop_table("job_discovery_runs")
    op.drop_index(op.f("ix_job_vacancies_state"), table_name="job_vacancies")
    op.drop_index(op.f("ix_job_vacancies_merged_into"), table_name="job_vacancies")
    op.drop_index(op.f("ix_job_vacancies_employer_key"), table_name="job_vacancies")
    op.drop_index(op.f("ix_job_vacancies_candidate_id"), table_name="job_vacancies")
    op.drop_table("job_vacancies")
    op.drop_index(op.f("ix_job_search_queries_candidate_id"), table_name="job_search_queries")
    op.drop_table("job_search_queries")
    op.drop_index(op.f("ix_job_import_records_candidate_id"), table_name="job_import_records")
    op.drop_table("job_import_records")
