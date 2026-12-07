"""Add external integrations, quota usage and Gmail ingestion state."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0005_integrations"
down_revision = "0004_assessment"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "external_integrations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=250), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("settings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("health", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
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
        op.f("ix_external_integrations_candidate_id"),
        "external_integrations",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "external_integration_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("integration_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("operation", sa.String(length=40), nullable=False),
        sa.Column("outcome", sa.String(length=40), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("estimated_usd", sa.Numeric(precision=14, scale=8), nullable=True),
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
            ["integration_id"],
            ["external_integrations.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_external_integration_requests_candidate_id"),
        "external_integration_requests",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_external_integration_requests_execution_id"),
        "external_integration_requests",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        "ix_external_requests_quota",
        "external_integration_requests",
        ["integration_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "gmail_mailboxes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("integration_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("checkpoint", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("next_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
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
            ["integration_id"],
            ["external_integrations.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("integration_id"),
    )
    op.create_index(
        op.f("ix_gmail_mailboxes_candidate_id"), "gmail_mailboxes", ["candidate_id"], unique=False
    )
    op.create_table(
        "gmail_processed_messages",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("mailbox_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.String(length=160), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["mailbox_id"],
            ["gmail_mailboxes.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("mailbox_id", "message_id"),
    )
    op.create_index(
        op.f("ix_gmail_processed_messages_candidate_id"),
        "gmail_processed_messages",
        ["candidate_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        op.f("ix_gmail_processed_messages_candidate_id"), table_name="gmail_processed_messages"
    )
    op.drop_table("gmail_processed_messages")
    op.drop_index(op.f("ix_gmail_mailboxes_candidate_id"), table_name="gmail_mailboxes")
    op.drop_table("gmail_mailboxes")
    op.drop_index("ix_external_requests_quota", table_name="external_integration_requests")
    op.drop_index(
        op.f("ix_external_integration_requests_execution_id"),
        table_name="external_integration_requests",
    )
    op.drop_index(
        op.f("ix_external_integration_requests_candidate_id"),
        table_name="external_integration_requests",
    )
    op.drop_table("external_integration_requests")
    op.drop_index(op.f("ix_external_integrations_candidate_id"), table_name="external_integrations")
    op.drop_table("external_integrations")
