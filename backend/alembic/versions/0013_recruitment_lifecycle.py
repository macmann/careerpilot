"""Persist Gmail recruitment checkpoints, lifecycle events and outbound notifications."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0013_recruitment_lifecycle"
down_revision = "0012_candidate_agent"
branch_labels = None
depends_on = None


def owned_columns():
    return (
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "candidate_id", sa.Uuid(), sa.ForeignKey("candidate_profiles.id"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def upgrade():
    op.add_column(
        "gmail_mailboxes",
        sa.Column(
            "recruitment_checkpoint", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
    )
    op.add_column("gmail_mailboxes", sa.Column("next_recruitment_at", sa.DateTime(timezone=True)))
    op.create_table(
        "recruitment_events",
        *owned_columns(),
        sa.Column("mailbox_id", sa.Uuid(), sa.ForeignKey("gmail_mailboxes.id")),
        sa.Column("message_id", sa.String(160)),
        sa.Column("thread_id", sa.String(160)),
        sa.Column("application_id", sa.Uuid(), sa.ForeignKey("application_executions.id")),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("association", sa.String(20), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True)),
        sa.Column("evidence", JSONB(), nullable=False),
        sa.UniqueConstraint("mailbox_id", "message_id", "category"),
    )
    op.create_table(
        "telegram_connections",
        *owned_columns(),
        sa.Column("token", sa.LargeBinary(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("bot_name", sa.String(64), nullable=False),
        sa.Column("chat_id", sa.BigInteger()),
        sa.Column("pair_hash", sa.String(64)),
        sa.Column("pair_until", sa.DateTime(timezone=True)),
        sa.Column("preferences", JSONB(), nullable=False),
        sa.UniqueConstraint("candidate_id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_table(
        "recruitment_notifications",
        *owned_columns(),
        sa.Column(
            "connection_id", sa.Uuid(), sa.ForeignKey("telegram_connections.id"), nullable=False
        ),
        sa.Column("identity", sa.String(100), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("body", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("provider_id", sa.BigInteger()),
        sa.Column("failure", sa.String(80)),
        sa.UniqueConstraint("connection_id", "identity"),
    )
    for table in ("recruitment_events", "telegram_connections", "recruitment_notifications"):
        op.create_index(f"ix_{table}_candidate_id", table, ["candidate_id"])
    op.create_index("ix_recruitment_events_mailbox_id", "recruitment_events", ["mailbox_id"])
    op.create_index(
        "ix_recruitment_events_application_id", "recruitment_events", ["application_id"]
    )
    op.create_index(
        "ix_recruitment_notification_due", "recruitment_notifications", ["status", "due_at"]
    )


def downgrade():
    op.drop_table("recruitment_notifications")
    op.drop_table("telegram_connections")
    op.drop_table("recruitment_events")
    op.drop_column("gmail_mailboxes", "next_recruitment_at")
    op.drop_column("gmail_mailboxes", "recruitment_checkpoint")
