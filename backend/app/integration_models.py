"""Candidate-owned integration configuration and processing records."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, candidate_table, text, timestamp

integrations = candidate_table(
    "external_integrations",
    text("provider", 24),
    text("name", 250),
    sa.Column("enabled", sa.Boolean, nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("platform_version", sa.Integer),
    sa.Column("settings", JSONB, nullable=False),
    sa.Column("health", JSONB, nullable=False),
    timestamp("updated_at"),
    timestamp("deleted_at", False),
)
sa.Index(
    "uq_external_platform_subscription",
    integrations.c.candidate_id,
    integrations.c.provider,
    unique=True,
    postgresql_where=sa.and_(
        integrations.c.platform_version.is_not(None), integrations.c.deleted_at.is_(None)
    ),
)
usage = candidate_table(
    "external_integration_requests",
    sa.Column("integration_id", UUID, sa.ForeignKey("external_integrations.id"), nullable=False),
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id"), index=True),
    text("operation", 40),
    text("outcome", 40),
    sa.Column("duration_ms", sa.Integer),
    sa.Column("estimated_usd", sa.Numeric(14, 8)),
)
sa.Index("ix_external_requests_quota", usage.c.integration_id, usage.c.created_at)

mailboxes = candidate_table(
    "gmail_mailboxes",
    sa.Column(
        "integration_id",
        UUID,
        sa.ForeignKey("external_integrations.id"),
        unique=True,
        nullable=False,
    ),
    text("email", 254),
    sa.Column("checkpoint", JSONB, nullable=False),
    sa.Column(
        "recruitment_checkpoint", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
    ),
    timestamp("next_recruitment_at", False),
    timestamp("next_sync_at", False),
    timestamp("last_sync_at", False),
)
mail_messages = candidate_table(
    "gmail_processed_messages",
    sa.Column("mailbox_id", UUID, sa.ForeignKey("gmail_mailboxes.id"), nullable=False),
    text("message_id", 160),
    sa.Column("result", JSONB, nullable=False),
    sa.UniqueConstraint("mailbox_id", "message_id"),
)
