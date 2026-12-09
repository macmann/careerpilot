"""Add the durable QA run queue."""

from alembic import op
from app.qa_models import qa_runs

revision = "0016_qa_automation"
down_revision = "0015_employer_feed_schedule"
branch_labels = None
depends_on = None


def upgrade():
    qa_runs.create(op.get_bind())


def downgrade():
    op.drop_table("qa_runs")
