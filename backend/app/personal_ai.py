"""Candidate selection overlays shared routing, never shared limits or administrative settings."""

from types import SimpleNamespace
from uuid import uuid4

import sqlalchemy as sa

from app.candidate import candidate_snapshot, version
from app.candidate_schemas import Provider
from app.db import owned
from app.models import credentials, profiles
from app.platform_services import shared
from app.vault import cipher

DOMAIN = "personal-openai"
MODELS = {
    "gpt-6-luna": "GPT-6 Luna (recommended)",
    "gpt-6.1-terra": "GPT-6.1 Terra",
    "gpt-6.2-sol": "GPT-6.2 Sol",
    "gpt-6.3-astra": "GPT-6.3 Astra",
    "gpt-5-mini": "GPT-5 mini",
    "gpt-4.1-mini": "GPT-4.1 mini",
    "gpt-4.1": "GPT-4.1",
    "gpt-4o-mini": "GPT-4o mini",
}


def selection(db, owner):
    return candidate_snapshot(db, owner, DOMAIN) if owner else None


def resolve(db, owner, domain):
    row = selection(db, owner)
    if not row or row.value["source"] == "platform":
        return None
    data = row.value
    if domain == "ai-routing":
        routing = shared(db, domain)
        routes = routing.value["routes"] if routing else {}
        value = {"routes": {k: {**v, "primary": None, "fallback": None} for k, v in routes.items()}}
    elif domain == "ai-connection":
        value = {"status": data["status"], "models": data.get("models", [])}
    else:
        value = Provider(
            enabled=data["status"] == "connected", default_model=data.get("model")
        ).model_dump()
    # Disjoint from monotonically increasing platform versions, including queued jobs.
    return SimpleNamespace(value=value, version=-row.version)


def secret(db, owner):
    return db.scalar(
        sa.select(credentials.c.encrypted_payload)
        .join_from(
            credentials,
            profiles,
            sa.and_(
                profiles.c.workspace_id == credentials.c.workspace_id,
                profiles.c.owner_user_id == credentials.c.owner_user_id,
            ),
        )
        .where(
            profiles.c.id == owner,
            credentials.c.provider == DOMAIN,
            credentials.c.credential_type == "secret",
        )
    )


def replace(db, actor, owner, source, key=None, model=None, models=None):
    db.execute(
        credentials.delete().where(
            owned(credentials, actor, "owner_user_id"), credentials.c.provider == DOMAIN
        )
    )
    if key:
        db.execute(
            credentials.insert().values(
                workspace_id=actor.workspace_id,
                owner_user_id=actor.user_id,
                provider=DOMAIN,
                credential_type="secret",
                status="stored",
                encrypted_payload=cipher.encrypt(key),
            )
        )
    version(
        db,
        owner,
        DOMAIN,
        {
            "source": source,
            "status": "connected" if key else "disabled",
            "model": model,
            "models": models or [],
            "revision": str(uuid4()),
        },
    )


def rejected(db, owner, error):
    row = selection(db, owner)
    if row and row.value["source"] == "personal":
        # Serialized with replacements by the AI budget lock. Never persist provider bodies.
        version(db, owner, DOMAIN, {**row.value, "status": "attention", "message": str(error)})
