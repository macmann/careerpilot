"""Durable QA queue and report storage."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, id_column, metadata, text, timestamp

qa_runs = sa.Table(
    "qa_runs",
    metadata,
    id_column(),
    sa.Column("workspace_id", UUID, nullable=False),
    sa.Column("user_id", UUID, nullable=False),
    sa.Column("test_workspace_id", UUID, unique=True),
    sa.Column("peer_workspace_id", UUID, unique=True),
    text("status", 16),
    text("mode", 16),
    sa.Column("outcome_detail", sa.String(160)),
    sa.Column("diagnostics", JSONB),
    text("origin", 512),
    text("revision", 80),
    sa.Column("retention_days", sa.Integer, nullable=False),
    sa.Column("telegram", sa.Boolean, nullable=False),
    sa.Column("ai_requested", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("analysis", JSONB),
    sa.Column("results", JSONB, nullable=False),
    timestamp(),
    timestamp("started_at", False),
    timestamp("heartbeat", False),
    timestamp("finished_at", False),
    sa.CheckConstraint(
        "status in ('queued','preparing','running','cancelling','completed','failed','cancelled','interrupted')"
    ),
)
sa.Index(
    "ix_qa_single_active",
    sa.literal_column("(1)"),
    unique=True,
    postgresql_where=qa_runs.c.status.in_(("queued", "preparing", "running", "cancelling")),
    _table=qa_runs,
)


def expires_at():
    return qa_runs.c.finished_at + qa_runs.c.retention_days * sa.text("interval '1 day'")
