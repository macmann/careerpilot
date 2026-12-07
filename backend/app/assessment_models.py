"""Candidate-private assessment artifacts and immutable decision history."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, candidate_table, text, timestamp

artifacts = candidate_table(
    "assessment_artifacts",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column("jd_id", UUID, sa.ForeignKey("job_description_versions.id"), nullable=False),
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id"), nullable=False),
    text("stage", 40),
    text("fingerprint", 64),
    sa.Column("result", JSONB, nullable=False),
    sa.Column("metadata", JSONB, nullable=False),
)
sa.Index(
    "ix_assessment_artifacts_cache",
    artifacts.c.candidate_id,
    artifacts.c.stage,
    artifacts.c.fingerprint,
)

decisions = candidate_table(
    "assessment_decisions",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column("jd_id", UUID, sa.ForeignKey("job_description_versions.id"), nullable=True),
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id"), nullable=True),
    text("fingerprint", 64),
    text("outcome", 40),
    sa.Column("inputs", JSONB, nullable=False),
    sa.Column("result", JSONB, nullable=False),
    sa.UniqueConstraint("candidate_id", "job_id", "fingerprint"),
)
assessment_runs = candidate_table(
    "assessment_runs",
    sa.Column(
        "execution_id", UUID, sa.ForeignKey("execution_runs.id"), nullable=False, unique=True
    ),
    sa.Column("configuration", JSONB, nullable=False),
    sa.Column("report", JSONB, nullable=False),
    timestamp("cancelled_at", False),
)
reviews = candidate_table(
    "assessment_reviews",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column(
        "decision_id", UUID, sa.ForeignKey("assessment_decisions.id"), nullable=False, unique=True
    ),
    text("status", 20),
    sa.Column("resolution", JSONB),
    timestamp("resolved_at", False),
)
