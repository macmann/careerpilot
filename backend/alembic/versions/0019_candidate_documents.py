"""Add private library, supporting fact evidence and package attachment revisions."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0019_candidate_documents"
down_revision = "0018_platform_services"
branch_labels = None
depends_on = None


def identity():
    return (
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "candidate_id", sa.Uuid(), sa.ForeignKey("candidate_profiles.id"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def upgrade():
    op.create_table(
        "candidate_library_documents",
        *identity(),
        sa.Column("file_id", sa.Uuid(), sa.ForeignKey("stored_files.id"), unique=True),
        sa.Column(
            "replaces_id", sa.Uuid(), sa.ForeignKey("candidate_library_documents.id"), unique=True
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("details", JSONB(), nullable=False),
        sa.Column("extracted", JSONB()),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("execution_runs.id")),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_table(
        "candidate_fact_evidence",
        *identity(),
        sa.Column(
            "document_id",
            sa.Uuid(),
            sa.ForeignKey("candidate_library_documents.id"),
            nullable=False,
        ),
        sa.Column("fact_id", sa.Uuid(), sa.ForeignKey("candidate_facts.id")),
        sa.Column("execution_id", sa.Uuid(), sa.ForeignKey("execution_runs.id")),
        sa.Column("section", sa.String(40), nullable=False),
        sa.Column("proposed", JSONB(), nullable=False),
        sa.Column("reviewed", JSONB()),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("excerpt", sa.String(1200), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("uncertainty", sa.String(600), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "application_package_support",
        *identity(),
        sa.Column(
            "package_id",
            sa.Uuid(),
            sa.ForeignKey("application_document_packages.id"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("entries", JSONB(), nullable=False),
        sa.Column("destination", sa.Text()),
        sa.Column("manifest_key", sa.String(64), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("package_id", "revision"),
    )
    for table, columns in (
        ("candidate_library_documents", ("candidate_id", "run_id")),
        ("candidate_fact_evidence", ("candidate_id", "document_id", "fact_id")),
        ("application_package_support", ("candidate_id",)),
    ):
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])

    op.execute("""
        INSERT INTO candidate_profiles(workspace_id, owner_user_id, display_name, status,
                                       locale, timezone, country, city, description)
        SELECT DISTINCT f.workspace_id, f.owner_user_id, u.display_name, 'active', 'en', 'UTC', '', '', ''
        FROM stored_files f JOIN users u ON u.id=f.owner_user_id
        WHERE f.category='document'
        ON CONFLICT (workspace_id, owner_user_id) DO NOTHING
    """)

    op.execute("""
        INSERT INTO candidate_library_documents(candidate_id, file_id, category, title, details, created_at)
        SELECT p.id, f.id, 'other', f.original_filename, '{}'::jsonb, f.created_at
        FROM stored_files f JOIN candidate_profiles p
          ON p.workspace_id=f.workspace_id AND p.owner_user_id=f.owner_user_id
        WHERE f.category='document'
    """)


def downgrade():
    op.drop_table("application_package_support")
    op.drop_table("candidate_fact_evidence")
    op.drop_table("candidate_library_documents")
