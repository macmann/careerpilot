"""Track browser-only preparation separately from submission authorization."""

import sqlalchemy as sa

from alembic import op

revision = "0011_browser_preparation"
down_revision = "0010_browser_auth_checkpoint"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "application_executions",
        sa.Column("preparation_only", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("application_executions", sa.Column("browser_prepared_key", sa.String(64)))


def downgrade():
    op.drop_column("application_executions", "browser_prepared_key")
    op.drop_column("application_executions", "preparation_only")
