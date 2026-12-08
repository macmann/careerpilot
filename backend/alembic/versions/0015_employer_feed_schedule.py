"""Add the independent employer-feed schedule cursor."""

import sqlalchemy as sa

from alembic import op

revision = "0015_employer_feed_schedule"
down_revision = "0014_browser_profile_reuse"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("candidate_agents", sa.Column("next_feed_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("candidate_agents", "next_feed_at")
