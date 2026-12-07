"""Add candidate-owned controlled browser review sessions."""

import sqlalchemy as sa

from alembic import op

revision = "0008_browser_sessions"
down_revision = "0007_applications"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "application_browser_sessions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application_executions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate_profiles.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_application_browser_sessions_application_id"),
        "application_browser_sessions",
        ["application_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_browser_sessions_candidate_id"),
        "application_browser_sessions",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        "ix_browser_session_active_application",
        "application_browser_sessions",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text("state IN ('observing', 'paused', 'takeover')"),
    )


def downgrade():
    op.drop_index(
        "ix_browser_session_active_application",
        table_name="application_browser_sessions",
        postgresql_where=sa.text("state IN ('observing', 'paused', 'takeover')"),
    )
    op.drop_index(
        op.f("ix_application_browser_sessions_candidate_id"),
        table_name="application_browser_sessions",
    )
    op.drop_index(
        op.f("ix_application_browser_sessions_application_id"),
        table_name="application_browser_sessions",
    )
    op.drop_table("application_browser_sessions")
