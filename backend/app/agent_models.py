"""Candidate agent controls and durable workflow stage reservations."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, candidate_table, text, timestamp

agents = candidate_table(
    "candidate_agents",
    text("state", 20),
    sa.Column("policy", JSONB, nullable=False),
    timestamp("next_discovery_at", False),
    timestamp("next_feed_at", False),
    timestamp("next_tick_at", False),
)
sa.Index("ix_candidate_agents_owner", agents.c.candidate_id, unique=True)

stages = candidate_table(
    "candidate_workflow_stages",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False),
    text("stage", 24),
    text("input_key", 64),
    sa.Column("run_id", UUID, sa.ForeignKey("execution_runs.id")),
    sa.Column("application_id", UUID, sa.ForeignKey("application_executions.id")),
)
sa.Index(
    "ix_candidate_workflow_identity",
    stages.c.candidate_id,
    stages.c.job_id,
    stages.c.stage,
    stages.c.input_key,
    unique=True,
)
sa.Index("ix_candidate_workflow_usage", stages.c.candidate_id, stages.c.created_at)
sa.Index("ix_candidate_workflow_application", stages.c.application_id)
