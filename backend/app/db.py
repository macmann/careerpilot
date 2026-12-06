from datetime import UTC, datetime

import sqlalchemy as sa
from redis import Redis

from app.config import load_config
from app.models import audit_events

config = load_config()
engine = sa.create_engine(
    config.database_url.get_secret_value(),
    pool_pre_ping=True,
    pool_size=4,
    max_overflow=2,
    pool_timeout=5,
    connect_args={"connect_timeout": 4},
    hide_parameters=True,
)
redis = Redis.from_url(
    config.redis_url.get_secret_value(),
    socket_timeout=3,
    socket_connect_timeout=3,
)


def now():
    return datetime.now(UTC)


def audit(db, correlation, event, resource, actor=None, resource_id=None, details=None):
    db.execute(
        audit_events.insert().values(
            workspace_id=actor.workspace_id if actor else None,
            actor_user_id=actor.user_id if actor else None,
            event_type=event,
            resource_type=resource,
            resource_id=resource_id,
            details=details or {},
            correlation_id=correlation,
        )
    )


def owned(table, actor, owner="user_id"):
    return sa.and_(
        table.c.workspace_id == actor.workspace_id,
        table.c[owner] == actor.user_id,
    )
