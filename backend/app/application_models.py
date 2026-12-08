"""Private application executions and append-only evidence."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.models import UUID, candidate_table, text, timestamp

applications = candidate_table(
    "application_executions",
    sa.Column("job_id", UUID, sa.ForeignKey("job_vacancies.id"), nullable=False, index=True),
    sa.Column(
        "package_id", UUID, sa.ForeignKey("application_document_packages.id"), nullable=False
    ),
    text("destination_key", 64),
    text("manifest_key", 64),
    text("state", 32),
    sa.Column("manifest", JSONB, nullable=False),
    sa.Column("approval", JSONB),
    sa.Column("receipt", JSONB),
    sa.Column("preparation_only", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("browser_prepared_key", sa.String(64)),
    timestamp("queued_at", False),
    timestamp("attempted_at", False),
    timestamp("finished_at", False),
)
sa.Index(
    "ix_application_live_vacancy",
    applications.c.candidate_id,
    applications.c.job_id,
    unique=True,
    postgresql_where=applications.c.state != "cancelled",
)
sa.Index(
    "ix_application_live_destination",
    applications.c.candidate_id,
    applications.c.destination_key,
    unique=True,
    postgresql_where=applications.c.state != "cancelled",
)

application_events = candidate_table(
    "application_execution_events",
    sa.Column(
        "application_id",
        UUID,
        sa.ForeignKey("application_executions.id"),
        nullable=False,
        index=True,
    ),
    text("event", 32),
    sa.Column("details", JSONB, nullable=False),
)


browser_sessions = candidate_table(
    "application_browser_sessions",
    sa.Column(
        "application_id",
        UUID,
        sa.ForeignKey("application_executions.id"),
        nullable=False,
        index=True,
    ),
    text("state", 20),
    timestamp("expires_at", False),
    timestamp("authenticated_at", False),
    sa.Column(
        "profile_id",
        UUID,
        sa.ForeignKey("application_browser_sessions.id", name="fk_browser_session_profile"),
    ),
)
sa.Index(
    "ix_browser_session_active_application",
    browser_sessions.c.application_id,
    unique=True,
    postgresql_where=browser_sessions.c.state.in_(("observing", "paused", "takeover")),
)
