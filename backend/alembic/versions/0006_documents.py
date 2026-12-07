"""Add candidate-private prepared documents and packages."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0006_documents"
down_revision = "0005_integrations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "document_preparation_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("report", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["execution_runs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("execution_id"),
    )
    op.create_index(
        op.f("ix_document_preparation_runs_candidate_id"),
        "document_preparation_runs",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "prepared_document_contents",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["execution_runs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_document_content_cache",
        "prepared_document_contents",
        ["candidate_id", "fingerprint"],
        unique=False,
    )
    op.create_index(
        op.f("ix_prepared_document_contents_candidate_id"),
        "prepared_document_contents",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_prepared_document_contents_job_id"),
        "prepared_document_contents",
        ["job_id"],
        unique=False,
    )
    op.create_table(
        "prepared_document_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("content_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("render_settings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("artifacts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("validation", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["content_id"],
            ["prepared_document_contents.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_document_render_cache",
        "prepared_document_versions",
        ["candidate_id", "fingerprint"],
        unique=False,
    )
    op.create_index(
        op.f("ix_prepared_document_versions_candidate_id"),
        "prepared_document_versions",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_prepared_document_versions_job_id"),
        "prepared_document_versions",
        ["job_id"],
        unique=False,
    )
    op.create_table(
        "application_document_packages",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("jd_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("cv_id", sa.Uuid(), nullable=True),
        sa.Column("letter_id", sa.Uuid(), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("quality", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["cv_id"],
            ["prepared_document_versions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["execution_runs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["jd_id"],
            ["job_description_versions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job_vacancies.id"],
        ),
        sa.ForeignKeyConstraint(
            ["letter_id"],
            ["prepared_document_versions.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_application_document_packages_candidate_id"),
        "application_document_packages",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_document_packages_job_id"),
        "application_document_packages",
        ["job_id"],
        unique=False,
    )
    op.create_index(
        "ix_application_package_current",
        "application_document_packages",
        ["candidate_id", "job_id"],
        unique=True,
        postgresql_where=sa.text("superseded_at IS NULL"),
    )
    op.create_table(
        "prepared_document_approvals",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["prepared_document_versions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_prepared_document_approvals_candidate_id"),
        "prepared_document_approvals",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_prepared_document_approvals_document_id"),
        "prepared_document_approvals",
        ["document_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        op.f("ix_prepared_document_approvals_document_id"), table_name="prepared_document_approvals"
    )
    op.drop_index(
        op.f("ix_prepared_document_approvals_candidate_id"),
        table_name="prepared_document_approvals",
    )
    op.drop_table("prepared_document_approvals")
    op.drop_index(
        "ix_application_package_current",
        table_name="application_document_packages",
        postgresql_where=sa.text("superseded_at IS NULL"),
    )
    op.drop_index(
        op.f("ix_application_document_packages_job_id"), table_name="application_document_packages"
    )
    op.drop_index(
        op.f("ix_application_document_packages_candidate_id"),
        table_name="application_document_packages",
    )
    op.drop_table("application_document_packages")
    op.drop_index(
        op.f("ix_prepared_document_versions_job_id"), table_name="prepared_document_versions"
    )
    op.drop_index(
        op.f("ix_prepared_document_versions_candidate_id"), table_name="prepared_document_versions"
    )
    op.drop_index("ix_document_render_cache", table_name="prepared_document_versions")
    op.drop_table("prepared_document_versions")
    op.drop_index(
        op.f("ix_prepared_document_contents_job_id"), table_name="prepared_document_contents"
    )
    op.drop_index(
        op.f("ix_prepared_document_contents_candidate_id"), table_name="prepared_document_contents"
    )
    op.drop_index("ix_document_content_cache", table_name="prepared_document_contents")
    op.drop_table("prepared_document_contents")
    op.drop_index(
        op.f("ix_document_preparation_runs_candidate_id"), table_name="document_preparation_runs"
    )
    op.drop_table("document_preparation_runs")
