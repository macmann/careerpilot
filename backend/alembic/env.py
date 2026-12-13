from sqlalchemy import text

from alembic import context
from app import (
    agent_models,  # noqa: F401
    application_models,  # noqa: F401
    assessment_models,  # noqa: F401
    document_models,  # noqa: F401
    integration_models,  # noqa: F401
    job_models,  # noqa: F401
    library_models,  # noqa: F401
    qa_models,  # noqa: F401
    recruitment_models,  # noqa: F401
)
from app.db import engine
from app.models import metadata

with engine.connect() as connection:
    connection.execute(text("select pg_advisory_lock(913781020)"))
    connection.commit()
    try:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
    finally:
        connection.rollback()
        connection.execute(text("select pg_advisory_unlock(913781020)"))
        connection.commit()
