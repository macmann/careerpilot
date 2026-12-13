"""Track the independent peer workspace for deployed QA."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0020_qa_peer_workspace"
down_revision = "0019_candidate_documents"
branch_labels = None
depends_on = None


def upgrade():
    # Revision 0016 creates the table from current metadata on fresh installs.
    columns = sa.inspect(op.get_bind()).get_columns("qa_runs")
    if not any(column["name"] == "peer_workspace_id" for column in columns):
        op.add_column("qa_runs", sa.Column("peer_workspace_id", postgresql.UUID(as_uuid=True)))
        op.create_unique_constraint(None, "qa_runs", ["peer_workspace_id"])


def downgrade():
    op.drop_constraint("qa_runs_peer_workspace_id_key", "qa_runs", type_="unique")
    op.drop_column("qa_runs", "peer_workspace_id")
