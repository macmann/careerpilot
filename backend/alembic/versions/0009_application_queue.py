"""Persist the timestamp for asynchronous application dispatch."""

import sqlalchemy as sa

from alembic import op

revision = "0009_application_queue"
down_revision = "0008_browser_sessions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "application_executions",
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_column("application_executions", "queued_at")
