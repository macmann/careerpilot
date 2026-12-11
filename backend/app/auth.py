from types import SimpleNamespace
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.db import audit, now
from app.models import memberships, sessions, users, workspaces
from app.schemas import (
    Account,
    AccountUpdate,
    AccountView,
    Login,
    Password,
    ResourceId,
    SessionView,
)
from app.security import (
    COOKIE,
    DB,
    Admin,
    PlatformAdmin,
    Session,
    csrf_token,
    dummy_password,
    hasher,
    membership,
    new_session,
    origin,
    rate_limit,
    verify,
)

router = APIRouter()


def identity(actor, csrf):
    return {
        "id": actor.user_id,
        "email": actor.email,
        "display_name": actor.display_name,
        "role": actor.role,
        "platform_admin": actor.platform_admin,
        "workspace_id": actor.workspace_id,
        "workspace_name": actor.workspace_name,
        "must_change_password": actor.must_change_password,
        "csrf": csrf,
    }


@router.post("/auth/login", response_model=SessionView)
def login(data: Login, request: Request, response: Response, db: DB):
    origin(request)
    email = data.email.lower()
    rate_limit(f"account:{email}", 8, 900)
    rate_limit(f"host:{request.client.host if request.client else 'unknown'}", 60, 900)
    user = db.execute(sa.select(users).where(users.c.email == email)).mappings().one_or_none()
    valid = verify(user.password_hash if user else dummy_password, data.password.get_secret_value())
    member = membership(db, user.id) if user else None
    if not valid or not member or user.status != "active":
        attempted_actor = (
            SimpleNamespace(workspace_id=member.workspace_id, user_id=None) if member else None
        )
        audit(db, request.state.correlation, "auth.failed", "session", attempted_actor)
        return JSONResponse(
            {
                "error": {
                    "code": "invalid_credentials",
                    "message": "Invalid email or password",
                    "correlation_id": str(request.state.correlation),
                }
            },
            status_code=401,
        )
    db.execute(users.update().where(users.c.id == user.id).values(last_login_at=now()))
    csrf = new_session(db, response, member.workspace_id, user.id)
    actor = SimpleNamespace(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=member.role,
        platform_admin=user.platform_admin,
        workspace_id=member.workspace_id,
        workspace_name=member.name,
        must_change_password=user.must_change_password,
    )
    audit(db, request.state.correlation, "auth.login", "session", actor)
    return identity(actor, csrf)


@router.get("/auth/me", response_model=SessionView)
def me(request: Request, actor: Session):
    return identity(actor, csrf_token(request.cookies[COOKIE]))


@router.post("/auth/logout", status_code=204)
def logout(request: Request, actor: Session, db: DB):
    audit(db, request.state.correlation, "auth.logout", "session", actor)
    db.execute(sessions.delete().where(sessions.c.id == actor.session_id))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE)
    return response


@router.post("/auth/change-password", response_model=SessionView)
def change_password(data: Password, request: Request, response: Response, actor: Session, db: DB):
    rate_limit(f"password:{actor.user_id}", 8, 900)
    previous = db.scalar(
        sa.select(users.c.password_hash)
        .where(
            users.c.id == actor.user_id,
        )
        .with_for_update()
    )
    new = data.new_password.get_secret_value()
    if not verify(previous, data.current_password.get_secret_value()):
        raise HTTPException(400, "Current password is incorrect")
    if verify(previous, new):
        raise HTTPException(400, "Choose a different password")
    db.execute(
        users.update()
        .where(users.c.id == actor.user_id)
        .values(
            password_hash=hasher.hash(new),
            must_change_password=False,
            updated_at=now(),
        )
    )
    db.execute(sessions.delete().where(sessions.c.user_id == actor.user_id))
    csrf = new_session(db, response, actor.workspace_id, actor.user_id)
    audit(db, request.state.correlation, "auth.password_changed", "user", actor, actor.user_id)
    return {**identity(actor, csrf), "must_change_password": False}


@router.get("/users", response_model=list[AccountView])
def list_users(actor: Admin, db: DB, limit: int = 25, offset: int = 0):
    return list(
        db.execute(
            sa.select(
                users.c.id,
                users.c.email,
                users.c.display_name,
                users.c.status,
                memberships.c.role,
            )
            .join(memberships, users.c.id == memberships.c.user_id)
            .where(memberships.c.workspace_id == actor.workspace_id)
            .order_by(users.c.email)
            .limit(max(1, min(100, limit)))
            .offset(max(0, offset))
        )
        .mappings()
        .all()
    )


@router.post("/users", status_code=201, response_model=ResourceId)
def create_user(data: Account, request: Request, actor: PlatformAdmin, db: DB):
    try:
        user_id = db.scalar(
            users.insert()
            .values(
                email=data.email.lower(),
                display_name=data.display_name,
                status="active",
                password_hash=hasher.hash(data.password.get_secret_value()),
                must_change_password=True,
            )
            .returning(users.c.id)
        )
    except IntegrityError:
        raise HTTPException(409, "An account already uses this email") from None
    workspace_id = db.scalar(
        workspaces.insert()
        .values(
            name="Personal workspace",
            status="active",
        )
        .returning(workspaces.c.id)
    )
    db.execute(memberships.insert().values(user_id=user_id, workspace_id=workspace_id, role="user"))
    audit(db, request.state.correlation, "user.created", "user", actor, user_id)
    return {"id": user_id}


@router.patch("/users/{user_id}", response_model=ResourceId)
def update_user(user_id: UUID, data: AccountUpdate, request: Request, actor: Admin, db: DB):
    if user_id == actor.user_id:
        raise HTTPException(400, "You cannot change your own role or account status")
    condition = sa.and_(
        memberships.c.workspace_id == actor.workspace_id, memberships.c.user_id == user_id
    )
    db.execute(
        sa.select(memberships)
        .where(
            memberships.c.workspace_id == actor.workspace_id,
        )
        .order_by(memberships.c.user_id)
        .with_for_update()
    ).all()
    # Another administrator may have disabled or demoted this actor during the request.
    if (
        db.scalar(
            sa.select(memberships.c.role)
            .join(users, users.c.id == memberships.c.user_id)
            .where(
                memberships.c.workspace_id == actor.workspace_id,
                memberships.c.user_id == actor.user_id,
                users.c.status == "active",
            )
        )
        != "admin"
    ):
        raise HTTPException(403, "Administrator access required")
    target = db.execute(
        sa.select(users.c.platform_admin)
        .join(
            memberships,
            users.c.id == memberships.c.user_id,
        )
        .where(condition)
        .with_for_update(of=users)
    ).first()
    if target is None:
        raise HTTPException(404, "Account not found")
    if target.platform_admin:
        raise HTTPException(403, "Platform administrator accounts require platform management")
    if db.execute(memberships.update().where(condition).values(role=data.role)).rowcount == 0:
        raise HTTPException(404, "Account not found")
    if (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(memberships)
            .where(memberships.c.user_id == user_id)
        )
        > 1
    ):
        raise HTTPException(409, "Multi-workspace accounts require centralized administration")
    db.execute(
        users.update().where(users.c.id == user_id).values(status=data.status, updated_at=now())
    )
    db.execute(sessions.delete().where(sessions.c.user_id == user_id))
    audit(db, request.state.correlation, "user.updated", "user", actor, user_id, data.model_dump())
    return {"id": user_id}
