"""OpenAI Chat Completions transport and candidate-owned vault settings."""

import http.client
import ipaddress
import json
import re
import socket
from urllib.parse import urlsplit

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request

from app.candidate import candidate, configuration, scope, snapshot, version
from app.candidate_schemas import ProviderUpdate
from app.db import audit, now, owned
from app.models import ai_usage, credentials
from app.resources import save
from app.security import DB, Actor, rate_limit
from app.vault import cipher

router = APIRouter(prefix="/integrations/ai")
KEY_PROVIDER = "candidate-ai"
OPENAI_URL = "https://api.openai.com/v1"


class ProviderError(Exception):
    pass


def endpoint(url):
    try:
        parts = urlsplit(url)
        host = parts.hostname
        if (
            parts.scheme != "https"
            or not host
            or parts.port not in (443, None)
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
            or any(ord(char) <= 32 for char in url)
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host)
            or "." not in host
            or not re.fullmatch(r"(?:/[a-zA-Z0-9_-]+)*/?", parts.path)
        ):
            raise ValueError
        return host, parts.path.rstrip("/")
    except ValueError:
        raise ProviderError("Use a public HTTPS provider URL on port 443") from None


def public_addresses(host):
    addresses = {row[4][0] for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    if not addresses or any(
        not ipaddress.ip_address(address).is_global or ipaddress.ip_address(address).is_multicast
        for address in addresses
    ):
        raise ProviderError("The provider hostname must resolve exclusively to public addresses")
    return sorted(addresses)


def provider_request(url, key, path, timeout=15, payload=None):
    host, prefix = endpoint(url)
    connection = http.client.HTTPSConnection(host, timeout=timeout)
    try:
        # Keep TLS hostname verification while pinning the TCP destination to a checked address.
        addresses = public_addresses(host)

        def connect(_address, timeout, source_address):
            for address in addresses:
                try:
                    return socket.create_connection((address, 443), timeout, source_address)
                except OSError:
                    continue
            raise OSError("No provider address was reachable")

        connection._create_connection = connect
        connection.request(
            "POST" if payload is not None else "GET",
            prefix + path,
            body=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status in (401, 403):
            raise ProviderError("The provider rejected the API key or model access")
        if response.status in (404, 405, 501) and path == "/models":
            return None
        if response.status != 200:
            raise ProviderError(f"The provider returned HTTP {response.status}")
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ProviderError("Provider response exceeded the size limit")
        result = json.loads(body)
        if not isinstance(result, dict):
            raise ProviderError("Provider returned an unexpected response")
        return result
    except TimeoutError:
        raise ProviderError("The provider request timed out") from None
    except (OSError, ValueError, UnicodeError, http.client.HTTPException):
        raise ProviderError("The provider connection or response was invalid") from None
    finally:
        connection.close()


def key_filter(actor):
    return sa.and_(
        owned(credentials, actor, "owner_user_id"),
        credentials.c.provider == KEY_PROVIDER,
        credentials.c.credential_type == "secret",
    )


def stored_key(db, actor):
    return db.scalar(sa.select(credentials.c.encrypted_payload).where(key_filter(actor)))


def provider_view(db, actor, owner):
    connection = snapshot(db, owner, "ai-connection")
    return {
        **configuration(db, owner, "ai-provider"),
        "masked": "••••••••" if stored_key(db, actor) else None,
        "connection": connection.value if connection else {"status": "untested", "models": []},
    }


@router.get("/provider")
def read_provider(actor: Actor, db: DB):
    return provider_view(db, actor, candidate(db, actor))


@router.put("/provider")
def update_provider(data: ProviderUpdate, request: Request, actor: Actor, db: DB):
    url = OPENAI_URL if data.kind == "openai" else data.base_url
    try:
        endpoint(url)
    except ProviderError as error:
        raise HTTPException(422, str(error)) from None
    owner = candidate(db, actor, lock=True, create=True)
    old = configuration(db, owner, "ai-provider")
    if old["base_url"] != url and data.api_key is None and stored_key(db, actor):
        raise HTTPException(422, "Enter a new API key when changing the provider endpoint")
    values = data.model_dump(exclude={"api_key"})
    values["base_url"] = url
    if data.api_key is not None:
        secret = data.api_key.get_secret_value()
        if not re.fullmatch(r"[!-~]+", secret):
            raise HTTPException(422, "API keys must contain printable characters without spaces")
        save(
            db,
            credentials,
            actor,
            {
                "provider": KEY_PROVIDER,
                "credential_type": "secret",
                "status": "stored",
                "encrypted_payload": cipher.encrypt(secret),
                "updated_at": now(),
            },
            "provider",
            "credential_type",
            owner="owner_user_id",
        )
        previous = snapshot(db, owner, "ai-key-revision")
        version(db, owner, "ai-key-revision", {"revision": previous.version + 1 if previous else 1})
    if data.enabled and not stored_key(db, actor):
        raise HTTPException(422, "Enter an API key before enabling the provider")
    version(db, owner, "ai-provider", values)
    if data.api_key is not None or any(
        old[field] != values[field]
        for field in (
            "base_url",
            "kind",
            "enabled",
        )
    ):
        version(db, owner, "ai-connection", {"status": "untested", "models": []})
    audit(db, request.state.correlation, "ai.provider_saved", "candidate", actor, owner)
    return provider_view(db, actor, owner)


@router.delete("/provider", status_code=204)
def delete_provider(request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    if owner is None:
        return
    db.execute(credentials.delete().where(key_filter(actor)))
    old = configuration(db, owner, "ai-provider")
    version(db, owner, "ai-provider", {**old, "enabled": False})
    version(db, owner, "ai-connection", {"status": "untested", "models": []})
    audit(db, request.state.correlation, "ai.credential_deleted", "candidate", actor, owner)


@router.post("/provider/test")
def test_provider(request: Request, actor: Actor, db: DB):
    rate_limit(f"provider-test:{actor.user_id}", 10, 3600)
    owner = candidate(db, actor, lock=True)
    provider = configuration(db, owner, "ai-provider")
    secret = stored_key(db, actor)
    if not owner or not secret or not provider["enabled"]:
        raise HTTPException(409, "Enable the provider and save an API key first")
    result = {"status": "connected", "models": [], "tested_at": now().isoformat()}
    try:
        models = provider_request(provider["base_url"], cipher.decrypt(secret), "/models")
        if models is None:
            model = provider["default_model"]
            if not model:
                result.update(
                    status="manual_model_required",
                    message="Enter a model ID to validate it with a metadata request",
                )
            else:
                from urllib.parse import quote

                provider_request(
                    provider["base_url"], cipher.decrypt(secret), f"/models/{quote(model, safe='')}"
                )
                result["models"] = [model]
        else:
            identifiers = models.get("data")
            if not isinstance(identifiers, list):
                raise ProviderError("Provider returned an invalid model list")
            result["models"] = sorted(
                {
                    item["id"]
                    for item in identifiers
                    if isinstance(item, dict)
                    and isinstance(item.get("id"), str)
                    and 0 < len(item["id"]) <= 200
                }
            )[:1000]
    except ProviderError as error:
        result.update(status="failed", message=str(error))
    version(db, owner, "ai-connection", result)
    audit(
        db,
        request.state.correlation,
        "ai.provider_tested",
        "candidate",
        actor,
        owner,
        {"status": result["status"]},
    )
    return result


@router.get("/usage")
def usage(actor: Actor, db: DB):
    return [
        dict(row)
        for row in db.execute(
            sa.select(ai_usage)
            .where(
                scope(ai_usage, candidate(db, actor)),
            )
            .order_by(ai_usage.c.created_at.desc(), ai_usage.c.id)
            .limit(100)
        ).mappings()
    ]
