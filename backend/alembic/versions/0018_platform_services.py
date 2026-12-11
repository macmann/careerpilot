"""Add explicit platform authority and isolated platform configuration."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0018_platform_services"
down_revision = "0017_qa_runtime_diagnostics"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("platform_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "platform_configuration",
        sa.Column("domain", sa.String(64), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("value", JSONB(), nullable=False),
        sa.Column("encrypted_secret", sa.LargeBinary()),
    )
    op.create_table(
        "platform_allowances",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("value", JSONB(), nullable=False),
    )
    op.add_column("external_integrations", sa.Column("platform_version", sa.Integer()))
    op.create_index(
        "uq_external_platform_subscription",
        "external_integrations",
        ["candidate_id", "provider"],
        unique=True,
        postgresql_where=sa.text("platform_version IS NOT NULL AND deleted_at IS NULL"),
    )
    op.add_column("telegram_connections", sa.Column("platform_version", sa.Integer()))
    op.alter_column("telegram_connections", "token", nullable=True)
    op.alter_column("telegram_connections", "token_hash", nullable=True)
    op.create_index(
        "uq_telegram_shared_chat",
        "telegram_connections",
        ["platform_version", "chat_id"],
        unique=True,
        postgresql_where=sa.text("platform_version IS NOT NULL"),
    )
    # Bootstrap is the only writer of this event. Fail closed if the record is ambiguous.
    op.execute("""
        UPDATE users SET platform_admin = true
        WHERE id = (
            SELECT DISTINCT resource_id FROM audit_events
            WHERE event_type = 'admin.initialized' AND resource_type = 'user'
              AND resource_id = actor_user_id
            AND (SELECT count(DISTINCT resource_id) FROM audit_events
                 WHERE event_type = 'admin.initialized' AND resource_type = 'user'
                   AND resource_id = actor_user_id) = 1
        )
    """)


def downgrade():
    op.drop_index("uq_telegram_shared_chat", table_name="telegram_connections")
    op.alter_column("telegram_connections", "token", nullable=False)
    op.alter_column("telegram_connections", "token_hash", nullable=False)
    op.drop_column("telegram_connections", "platform_version")
    op.drop_index("uq_external_platform_subscription", table_name="external_integrations")
    op.drop_column("external_integrations", "platform_version")
    op.drop_table("platform_allowances")
    op.drop_table("platform_configuration")
    op.drop_column("users", "platform_admin")
