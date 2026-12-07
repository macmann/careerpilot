"""Candidate-private generated versions, immutable artifacts and preparation history."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, candidate_table, text, timestamp

document_contents = candidate_table(
    "prepared_document_contents",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id"), nullable=False),
    text("kind", 16),
    text("fingerprint", 64),
    sa.Column("content", JSONB, nullable=False),
    sa.Column("provenance", JSONB, nullable=False),
)
sa.Index(
    "ix_document_content_cache", document_contents.c.candidate_id, document_contents.c.fingerprint
)

document_versions = candidate_table(
    "prepared_document_versions",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column("content_id", UUID, sa.ForeignKey("prepared_document_contents.id"), nullable=False),
    text("kind", 16),
    text("fingerprint", 64),
    sa.Column("render_settings", JSONB, nullable=False),
    sa.Column("artifacts", JSONB, nullable=False),
    sa.Column("validation", JSONB, nullable=False),
)
sa.Index(
    "ix_document_render_cache", document_versions.c.candidate_id, document_versions.c.fingerprint
)

document_approvals = candidate_table(
    "prepared_document_approvals",
    sa.Column(
        "document_id",
        UUID,
        sa.ForeignKey("prepared_document_versions.id"),
        nullable=False,
        index=True,
    ),
    sa.Column("reviewer_id", UUID, sa.ForeignKey("users.id"), nullable=False),
    text("decision", 20),
    sa.Column("note", sa.Text, nullable=False),
)

packages = candidate_table(
    "application_document_packages",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column("jd_id", UUID, sa.ForeignKey("job_description_versions.id"), nullable=False),
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id"), nullable=False),
    sa.Column("cv_id", UUID, sa.ForeignKey("prepared_document_versions.id")),
    sa.Column("letter_id", UUID, sa.ForeignKey("prepared_document_versions.id")),
    text("fingerprint", 64),
    sa.Column("manifest", JSONB, nullable=False),
    sa.Column("quality", JSONB, nullable=False),
    timestamp("superseded_at", False),
)
sa.Index(
    "ix_application_package_current",
    packages.c.candidate_id,
    packages.c.job_id,
    unique=True,
    postgresql_where=packages.c.superseded_at.is_(None),
)

document_runs = candidate_table(
    "document_preparation_runs",
    sa.Column(
        "execution_id", UUID, sa.ForeignKey("execution_runs.id"), nullable=False, unique=True
    ),
    sa.Column("configuration", JSONB, nullable=False),
    sa.Column("report", JSONB, nullable=False),
    timestamp("cancelled_at", False),
)
