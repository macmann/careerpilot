"""Private recruitment events and notification outbox."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, candidate_table, text, timestamp

events = candidate_table(
    "recruitment_events",
    sa.Column("mailbox_id", UUID, sa.ForeignKey("gmail_mailboxes.id"), index=True),
    sa.Column("message_id", sa.String(160)),
    sa.Column("thread_id", sa.String(160)),
    sa.Column("application_id", UUID, sa.ForeignKey("application_executions.id"), index=True),
    text("category", 40),
    text("association", 20),
    timestamp("occurred_at", False),
    sa.Column("evidence", JSONB, nullable=False),
    sa.UniqueConstraint("mailbox_id", "message_id", "category"),
)

telegram = candidate_table(
    "telegram_connections",
    sa.Column("token", sa.LargeBinary, nullable=False),
    text("token_hash", 64),
    text("bot_name", 64),
    sa.Column("chat_id", sa.BigInteger),
    sa.Column("pair_hash", sa.String(64)),
    timestamp("pair_until", False),
    sa.Column("preferences", JSONB, nullable=False),
    sa.UniqueConstraint("candidate_id"),
    sa.UniqueConstraint("token_hash"),
)

notifications = candidate_table(
    "recruitment_notifications",
    sa.Column("connection_id", UUID, sa.ForeignKey("telegram_connections.id"), nullable=False),
    text("identity", 100),
    text("category", 40),
    text("body", 1000),
    text("status", 20),
    timestamp("due_at", False),
    timestamp("delivered_at", False),
    sa.Column("attempts", sa.Integer, nullable=False),
    sa.Column("provider_id", sa.BigInteger),
    sa.Column("failure", sa.String(80)),
    sa.UniqueConstraint("connection_id", "identity"),
)
sa.Index("ix_recruitment_notification_due", notifications.c.status, notifications.c.due_at)
