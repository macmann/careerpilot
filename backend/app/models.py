import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData()
UUID = sa.Uuid(as_uuid=True)
UTC = sa.DateTime(timezone=True)


def id_column():
    return sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def timestamp(name="created_at", default=True):
    return sa.Column(
        name, UTC, nullable=not default, server_default=sa.func.now() if default else None
    )


def text(name, length, **kwargs):
    return sa.Column(name, sa.String(length), nullable=False, **kwargs)


workspaces = sa.Table(
    "workspaces",
    metadata,
    id_column(),
    text("name", 120),
    text("status", 16),
    timestamp(),
    timestamp("updated_at"),
    sa.CheckConstraint("status in ('active', 'disabled')"),
)
users = sa.Table(
    "users",
    metadata,
    id_column(),
    text("email", 254, unique=True),
    text("display_name", 120),
    text("password_hash", 255),
    text("status", 16),
    sa.Column("must_change_password", sa.Boolean, nullable=False),
    sa.Column("platform_admin", sa.Boolean, nullable=False, server_default=sa.false()),
    timestamp(),
    timestamp("updated_at"),
    timestamp("last_login_at", False),
    sa.CheckConstraint("status in ('active', 'disabled')"),
)
memberships = sa.Table(
    "workspace_memberships",
    metadata,
    sa.Column("workspace_id", UUID, sa.ForeignKey("workspaces.id"), primary_key=True),
    sa.Column("user_id", UUID, sa.ForeignKey("users.id"), primary_key=True, index=True),
    text("role", 16),
    timestamp(),
    sa.CheckConstraint("role in ('admin', 'user')"),
)


def owned(name, *columns, owner="user_id"):
    return sa.Table(
        name,
        metadata,
        id_column(),
        sa.Column("workspace_id", UUID, nullable=False),
        sa.Column(owner, UUID, nullable=False),
        *columns,
        sa.ForeignKeyConstraint(
            ["workspace_id", owner],
            ["workspace_memberships.workspace_id", "workspace_memberships.user_id"],
        ),
        sa.Index(f"ix_{name}_owner", "workspace_id", owner),
    )


profiles = owned(
    "candidate_profiles",
    text("display_name", 120),
    text("status", 16),
    text("locale", 32),
    text("timezone", 64),
    text("country", 80),
    text("city", 100),
    text("description", 4000),
    timestamp(),
    timestamp("updated_at"),
    sa.UniqueConstraint("workspace_id", "owner_user_id"),
    owner="owner_user_id",
)
settings = owned(
    "user_settings",
    text("namespace", 64),
    sa.Column("version", sa.Integer, nullable=False),
    sa.Column("value", JSONB, nullable=False),
    timestamp("updated_at"),
    sa.UniqueConstraint("workspace_id", "user_id", "namespace"),
    sa.CheckConstraint("version > 0"),
)
credentials = owned(
    "integration_credentials",
    text("provider", 80),
    text("credential_type", 40),
    sa.Column("encrypted_payload", sa.LargeBinary, nullable=False),
    text("status", 16),
    timestamp(),
    timestamp("updated_at"),
    sa.UniqueConstraint("workspace_id", "owner_user_id", "provider", "credential_type"),
    owner="owner_user_id",
)
schedules = owned(
    "scheduled_tasks",
    text("task_type", 30),
    sa.Column("configuration", JSONB, nullable=False),
    text("timezone", 64),
    sa.Column("enabled", sa.Boolean, nullable=False),
    timestamp("next_execution_at", False),
    timestamp("last_execution_at", False),
    timestamp(),
    timestamp("updated_at"),
    sa.UniqueConstraint("workspace_id", "user_id", "task_type"),
)
runs = owned(
    "execution_runs",
    text("run_type", 30),
    text("status", 16),
    text("trigger_type", 16),
    timestamp("started_at", False),
    timestamp("completed_at", False),
    sa.Column("error_summary", sa.String(200)),
    sa.Column("result", JSONB),
    sa.Column("correlation_id", UUID, nullable=False),
    timestamp(),
    sa.Column("schedule_id", UUID, sa.ForeignKey("scheduled_tasks.id")),
    timestamp("scheduled_for", False),
    sa.UniqueConstraint("schedule_id", "scheduled_for"),
    sa.CheckConstraint("status in ('queued', 'running', 'succeeded', 'failed')"),
)
sa.Index(
    "ux_diagnostic_inflight",
    runs.c.workspace_id,
    runs.c.user_id,
    runs.c.run_type,
    unique=True,
    postgresql_where=runs.c.status.in_(("queued", "running")),
)
files = owned(
    "stored_files",
    text("storage_key", 64, unique=True),
    text("original_filename", 255),
    text("mime_type", 100),
    sa.Column("size", sa.BigInteger, nullable=False),
    text("checksum", 64),
    text("category", 32),
    timestamp(),
    sa.CheckConstraint("size > 0"),
    owner="owner_user_id",
)
audit_events = sa.Table(
    "audit_events",
    metadata,
    id_column(),
    sa.Column("workspace_id", UUID, sa.ForeignKey("workspaces.id"), index=True),
    sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id")),
    text("event_type", 64),
    text("resource_type", 64),
    sa.Column("resource_id", UUID),
    sa.Column("details", JSONB, nullable=False),
    sa.Column("correlation_id", UUID, nullable=False),
    timestamp(),
)
sessions = owned(
    "sessions",
    text("token_hash", 64, unique=True),
    timestamp("expires_at", False),
    timestamp(),
)


# Phase 02 candidate-owned records. The existing profile is the ownership root.
def candidate_table(name, *columns):
    return sa.Table(
        name,
        metadata,
        id_column(),
        sa.Column(
            "candidate_id", UUID, sa.ForeignKey("candidate_profiles.id"), nullable=False, index=True
        ),
        *columns,
        timestamp(),
    )


candidate_versions = candidate_table(
    "candidate_versions",
    text("domain", 64),
    sa.Column("version", sa.Integer, nullable=False),
    sa.Column("value", JSONB, nullable=False),
    sa.UniqueConstraint("candidate_id", "domain", "version"),
)
cv_versions = candidate_table(
    "master_cv_versions",
    sa.Column("file_id", UUID, sa.ForeignKey("stored_files.id"), nullable=True, unique=True),
    text("filename", 255),
    text("checksum", 64),
    sa.Column("active", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("extracted_text", sa.Text),
    timestamp("deleted_at", False),
)
sa.Index(
    "ux_master_cv_active",
    cv_versions.c.candidate_id,
    unique=True,
    postgresql_where=cv_versions.c.active,
)
facts = candidate_table(
    "candidate_facts",
    text("section", 40),
    sa.Column("value", JSONB, nullable=False),
    text("status", 24),
    sa.Column("cv_id", UUID, sa.ForeignKey("master_cv_versions.id")),
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id")),
    sa.Column("evidence", sa.Text),
    timestamp("verified_at", False),
    timestamp("updated_at"),
)
ai_usage = candidate_table(
    "candidate_ai_usage",
    sa.Column("execution_id", UUID, sa.ForeignKey("execution_runs.id"), nullable=False),
    text("task", 40),
    text("model", 200),
    text("provider", 24),
    sa.Column("usage", JSONB),
    sa.Column("estimated_cost", sa.Numeric(14, 8)),
    sa.Column("duration_ms", sa.Integer, nullable=False),
    sa.Column("success", sa.Boolean, nullable=False),
)
ai_jobs = candidate_table(
    "candidate_jobs",
    sa.Column(
        "execution_id", UUID, sa.ForeignKey("execution_runs.id"), nullable=False, unique=True
    ),
    sa.Column("cv_id", UUID, sa.ForeignKey("master_cv_versions.id")),
    text("fingerprint", 64, index=True),
    sa.Column("context", JSONB, nullable=False),
)

platform_configuration = sa.Table(
    "platform_configuration",
    metadata,
    text("domain", 64, primary_key=True),
    sa.Column("version", sa.Integer, nullable=False),
    sa.Column("value", JSONB, nullable=False),
    sa.Column("encrypted_secret", sa.LargeBinary),
)
platform_allowances = sa.Table(
    "platform_allowances",
    metadata,
    sa.Column("user_id", UUID, sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("value", JSONB, nullable=False),
)
