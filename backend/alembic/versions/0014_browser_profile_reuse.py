"""Track the owned browser profile associated with a review session."""

import sqlalchemy as sa

from alembic import op

revision = "0014_browser_profile_reuse"
down_revision = "0013_recruitment_lifecycle"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "application_browser_sessions",
        sa.Column(
            "profile_id",
            sa.Uuid(),
            sa.ForeignKey("application_browser_sessions.id", name="fk_browser_session_profile"),
        ),
    )


def downgrade():
    op.drop_column("application_browser_sessions", "profile_id")
