import hmac
import secrets
from datetime import timedelta
from typing import Annotated
from uuid import UUID, uuid4

import sqlalchemy as sa
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request, Response
from pydantic import EmailStr, TypeAdapter

from app.db import audit, config, engine, now, redis
from app.models import memberships, sessions, users, workspaces

COOKIE = "cp_session"
hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
dummy_password = hasher.hash(secrets.token_urlsafe(32))


def digest(value):
    return hmac.digest(
        config.app_secret_key.get_secret_value().encode(), value.encode(), "sha256"
    ).hex()


def csrf_token(token):
    return digest(f"csrf:{token}")


def verify(encoded, password):
    if len(password.encode()) > 512:
        return False
    try:
        return hasher.verify(encoded, password)
    except VerificationError:
        return False


def rate_limit(key, maximum, window):
    current = redis.eval(
        "local n=redis.call('INCR',KEYS[1]); "
        "if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]); end; return n",
        1,
        f"careerpilot:rate:{digest(key)}",
        window,
    )
    if current > maximum:
        raise HTTPException(
            429, "Too many attempts. Try again later.", {"Retry-After": str(window)}
        )


def origin(request):
    if request.headers.get("origin") != config.app_base_url:
        raise HTTPException(403, "Request origin could not be verified")


def db_session():
    with engine.begin() as db:
        yield db


DB = Annotated[sa.Connection, Depends(db_session, scope="function")]


def actor_for(db, token):
    if not token or len(token) != 43:
        return None
    return (
        db.execute(
            sa.select(
                sessions.c.workspace_id,
                sessions.c.user_id,
                sessions.c.id.label("session_id"),
                memberships.c.role,
                users.c.email,
                users.c.display_name,
                users.c.must_change_password,
                users.c.platform_admin,
                workspaces.c.name.label("workspace_name"),
            )
            .select_from(
                sessions.join(users, sessions.c.user_id == users.c.id)
                .join(
                    memberships,
                    sa.and_(
                        sessions.c.workspace_id == memberships.c.workspace_id,
                        sessions.c.user_id == memberships.c.user_id,
                    ),
                )
                .join(workspaces, sessions.c.workspace_id == workspaces.c.id)
            )
            .where(
                sessions.c.token_hash == digest(f"session:{token}"),
                sessions.c.expires_at > now(),
                users.c.status == "active",
                workspaces.c.status == "active",
            )
        )
        .mappings()
        .one_or_none()
    )


def authenticated(request: Request, db: DB):
    token = request.cookies.get(COOKIE, "")
    actor = actor_for(db, token)
    if not actor:
        raise HTTPException(401, "Sign in to continue")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin(request)
        supplied = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(supplied.encode(), csrf_token(token).encode()):
            raise HTTPException(403, "Request security token could not be verified")
    return actor


Session = Annotated[sa.RowMapping, Depends(authenticated)]


def active(actor: Session):
    if actor.must_change_password:
        raise HTTPException(403, "Change your temporary password to continue")
    return actor


Actor = Annotated[sa.RowMapping, Depends(active)]


def administrator(actor: Actor):
    if actor.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return actor


Admin = Annotated[sa.RowMapping, Depends(administrator)]


def platform_administrator(actor: Actor):
    if not actor.platform_admin:
        raise HTTPException(403, "Platform administrator access required")
    return actor


PlatformAdmin = Annotated[sa.RowMapping, Depends(platform_administrator)]


def membership(db, user_id):
    return db.execute(
        sa.select(memberships.c.workspace_id, memberships.c.role, workspaces.c.name)
        .join(workspaces, memberships.c.workspace_id == workspaces.c.id)
        .where(memberships.c.user_id == user_id, workspaces.c.status == "active")
        .order_by(memberships.c.created_at, memberships.c.workspace_id)
        .limit(1)
    ).one_or_none()


def new_session(db, response: Response, workspace_id: UUID, user_id: UUID):
    token = secrets.token_urlsafe(32)
    db.execute(sessions.delete().where(sessions.c.expires_at <= now()))
    db.execute(
        sessions.insert().values(
            workspace_id=workspace_id,
            user_id=user_id,
            token_hash=digest(f"session:{token}"),
            expires_at=now() + timedelta(hours=12),
        )
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=43200,
        secure=config.app_env == "production",
        httponly=True,
        samesite="strict",
        path="/",
    )
    return csrf_token(token)


def bootstrap():
    with engine.begin() as db:
        db.execute(sa.text("select pg_advisory_xact_lock(913781021)"))
        if db.scalar(sa.select(sa.func.count()).select_from(users)):
            return
        password = config.initial_admin_password.get_secret_value()
        if not config.initial_admin_email or not 12 <= len(password) <= 128:
            raise RuntimeError(
                "Set INITIAL_ADMIN_EMAIL and an INITIAL_ADMIN_PASSWORD of 12–128 characters"
            )
        try:
            email = TypeAdapter(EmailStr).validate_python(config.initial_admin_email).lower()
        except ValueError:
            raise RuntimeError("Set a valid INITIAL_ADMIN_EMAIL") from None
        workspace = db.scalar(
            workspaces.insert()
            .values(
                name="Personal workspace",
                status="active",
            )
            .returning(workspaces.c.id)
        )
        user = db.scalar(
            users.insert()
            .values(
                email=email,
                display_name="Administrator",
                password_hash=hasher.hash(password),
                status="active",
                must_change_password=True,
                platform_admin=True,
            )
            .returning(users.c.id)
        )
        db.execute(memberships.insert().values(workspace_id=workspace, user_id=user, role="admin"))
        actor = (
            db.execute(
                sa.select(memberships).where(
                    memberships.c.user_id == user,
                )
            )
            .mappings()
            .one()
        )
        audit(db, uuid4(), "admin.initialized", "user", actor, user)
