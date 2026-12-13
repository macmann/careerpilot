"""Supporting documents use existing candidate and private-file ownership roots."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, candidate_table, text, timestamp

library_documents = candidate_table(
    "candidate_library_documents",
    sa.Column("file_id", UUID, sa.ForeignKey("stored_files.id"), unique=True),
    sa.Column("replaces_id", UUID, sa.ForeignKey("candidate_library_documents.id"), unique=True),
    sa.Column("version", sa.Integer, nullable=False, server_default="1"),
    text("category", 32),
    text("title", 255),
    sa.Column("details", JSONB, nullable=False),
    sa.Column("extracted", JSONB),
    sa.Column("run_id", UUID, sa.ForeignKey("execution_runs.id"), index=True),
    timestamp("archived_at", False),
    timestamp("updated_at"),
)

fact_evidence = candidate_table(
    "candidate_fact_evidence",
    sa.Column(
        "document_id",
        UUID,
        sa.ForeignKey("candidate_library_documents.id"),
        nullable=False,
        index=True,
    ),
    sa.Column("fact_id", UUID, sa.ForeignKey("candidate_facts.id"), index=True),
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id")),
    text("section", 40),
    sa.Column("proposed", JSONB, nullable=False),
    sa.Column("reviewed", JSONB),
    sa.Column("page", sa.Integer, nullable=False),
    text("excerpt", 1200),
    text("model", 200),
    text("uncertainty", 600),
    text("status", 24),
    timestamp("verified_at", False),
)
package_support = candidate_table(
    "application_package_support",
    sa.Column(
        "package_id", UUID, sa.ForeignKey("application_document_packages.id"), nullable=False
    ),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("entries", JSONB, nullable=False),
    sa.Column("destination", sa.Text),
    text("manifest_key", 64),
    timestamp("approved_at", False),
    sa.UniqueConstraint("package_id", "revision"),
)
