"""Candidate-private vacancy persistence."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, candidate_table, text, timestamp

vacancies = candidate_table(
    "job_vacancies",
    text("employer_key", 250, index=True),
    sa.Column("details", JSONB, nullable=False),
    text("state", 32, index=True),
    sa.Column("decision", JSONB, nullable=False),
    sa.Column("merged_into", UUID, sa.ForeignKey("job_vacancies.id"), index=True),
    timestamp("last_seen_at"),
)
listings = candidate_table(
    "job_source_listings",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    text("source", 40),
    text("identity", 64),
    sa.Column("details", JSONB, nullable=False),
    timestamp("last_seen_at"),
    sa.UniqueConstraint("candidate_id", "source", "identity"),
)
descriptions = candidate_table(
    "job_description_versions",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column("listing_id", UUID, sa.ForeignKey("job_source_listings.id"), nullable=False),
    text("checksum", 64),
    sa.Column("original", sa.Text, nullable=False),
    sa.Column("normalized", sa.Text, nullable=False),
    sa.Column("metadata", JSONB, nullable=False),
)
duplicates = candidate_table(
    "job_duplicate_candidates",
    sa.Column("left_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column("right_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    text("status", 20),
    sa.Column("evidence", JSONB, nullable=False),
    timestamp("resolved_at", False),
    sa.UniqueConstraint("candidate_id", "left_id", "right_id"),
)
job_events = candidate_table(
    "job_processing_events",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    text("event", 40),
    sa.Column("details", JSONB, nullable=False),
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id"), index=True),
)
job_imports = candidate_table(
    "job_import_records",
    text("kind", 40),
    text("checksum", 64),
    sa.Column("result", JSONB, nullable=False),
    sa.UniqueConstraint("candidate_id", "kind", "checksum"),
)
queries = candidate_table(
    "job_search_queries",
    sa.Column("value", JSONB, nullable=False),
    timestamp("last_run_at", False),
    timestamp("archived_at", False),
)
discovery_runs = candidate_table(
    "job_discovery_runs",
    sa.Column(
        "execution_id", UUID, sa.ForeignKey("execution_runs.id"), unique=True, nullable=False
    ),
    sa.Column("configuration", JSONB, nullable=False),
    sa.Column("report", JSONB, nullable=False),
    timestamp("cancelled_at", False),
)
