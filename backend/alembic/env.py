from sqlalchemy import text

from alembic import context
from app.db import engine
from app.models import metadata

with engine.connect() as connection:
    connection.execute(text("select pg_advisory_lock(913781020)"))
    connection.commit()
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
