"""Persist sanitized QA subprocess diagnostics."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0017_qa_runtime_diagnostics"
down_revision = "0016_qa_automation"
branch_labels = None
depends_on = None


def upgrade():
    # Revision 0016 creates the table from current metadata on fresh installs.
    columns = sa.inspect(op.get_bind()).get_columns("qa_runs")
    if not any(column["name"] == "diagnostics" for column in columns):
        op.add_column("qa_runs", sa.Column("diagnostics", JSONB))


def downgrade():
    op.drop_column("qa_runs", "diagnostics")
