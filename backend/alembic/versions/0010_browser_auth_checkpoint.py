"""Record controlled browser authentication checkpoints."""

import sqlalchemy as sa

from alembic import op

revision = "0010_browser_auth_checkpoint"
down_revision = "0009_application_queue"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "application_browser_sessions",
        sa.Column("authenticated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_column("application_browser_sessions", "authenticated_at")
