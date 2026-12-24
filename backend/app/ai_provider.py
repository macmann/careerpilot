"""OpenAI Chat Completions transport and candidate-owned vault settings."""

import http.client
import ipaddress
import json
import re
import socket
from contextvars import ContextVar
from time import monotonic
from urllib.parse import urlsplit

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request

from app.candidate import candidate, configuration, scope, snapshot
from app.candidate_schemas import ProviderUpdate
from app.db import audit, now, owned
from app.models import ai_usage, candidate_versions, credentials
from app.platform_services import lock_ai, save_shared, shared
from app.security import DB, Actor, PlatformAdmin, rate_limit
from app.vault import cipher

router = APIRouter(prefix="/integrations/ai")
KEY_PROVIDER = "candidate-ai"
OPENAI_URL = "https://api.openai.com/v1"
transport_observation = ContextVar("ai_transport_observation", default=None)


class ProviderError(Exception):
    pass


class TransportTimeout(ProviderError):
    def __init__(self, phase):
        self.category = phase + "_timeout"
        super().__init__("The provider request timed out")


class AccessError(ProviderError):
    """Credential, billing or model access requires intervention."""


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
    deadline = monotonic() + timeout
    connection = http.client.HTTPSConnection(host, timeout=min(8, timeout))
    phase = "connection"

    def remaining():
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise TimeoutError
        return seconds

    try:
        # Keep hostname verification and the validated public TCP destination.
        addresses = public_addresses(host)

        def connect(_address, timeout, source_address):
            for address in addresses:
                try:
                    return socket.create_connection(
                        (address, 443), min(timeout, remaining()), source_address
                    )
                except TimeoutError:
                    raise
                except OSError:
                    continue
            raise OSError("No provider address was reachable")

        connection._create_connection = connect
        connection.connect()
        transport = connection.sock
        phase = "request"
        transport.settimeout(remaining())
        connection.request(
            "POST" if payload is not None else "GET",
            prefix + path,
            body=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        phase = "response"
        transport.settimeout(remaining())
        response = connection.getresponse()
        observation = transport_observation.get()
        if observation is not None:
            observation["http_status"] = response.status
            headers = getattr(response, "headers", None)
            request_id = headers.get("x-request-id", "") if headers is not None else ""
            if url == OPENAI_URL and re.fullmatch(r"req_[a-zA-Z0-9]{6,80}", request_id):
                observation["provider_request_id"] = request_id
        phase = "read"

        def bounded_body(limit):
            body = bytearray()
            while len(body) < limit:
                transport.settimeout(remaining())
                block = response.read1(min(65536, limit - len(body)))
                if not block:
                    break
                body.extend(block)
            return bytes(body)

        if response.status in (401, 403):
            raise AccessError("The provider rejected the API key or model access")
        if response.status == 400 and path == "/chat/completions" and url == OPENAI_URL:
            raise ProviderError(
                "OpenAI rejected this request. Check model compatibility or try another model"
            )
        if response.status == 402 or (
            response.status == 429 and b"insufficient_quota" in bounded_body(8192)
        ):
            raise AccessError("Check billing and available quota with your AI provider")
        if response.status == 429:
            raise ProviderError("AI rate limit reached. Wait before retrying or check your quota")
        if response.status == 404 and path != "/models":
            raise AccessError(
                "The selected model is unavailable. Check access or choose another model"
            )
        if response.status in (404, 405, 501) and path == "/models":
            return None
        if response.status != 200:
            raise ProviderError(f"The provider returned HTTP {response.status}")
        body = bounded_body(2_000_001)
        if len(body) > 2_000_000:
            raise ProviderError("Provider response exceeded the size limit")
        result = json.loads(body)
        if not isinstance(result, dict):
            raise ProviderError("Provider returned an unexpected response")
        return result
    except TimeoutError:
        raise TransportTimeout(phase) from None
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


def stored_key(db, actor, owner=None):
    from app.personal_ai import secret, selection

    row = selection(db, owner)
    if row and row.value["source"] != "platform":
        return secret(db, owner) if row.value["status"] == "connected" else None
    row = shared(db, "ai-provider")
    return row.encrypted_secret if row else None


def provider_view(db, actor, owner=None):
    connection = snapshot(db, owner, "ai-connection")
    return {
        **configuration(db, owner, "ai-provider"),
        "masked": "••••••••" if stored_key(db, actor) else None,
        "connection": connection.value if connection else {"status": "untested", "models": []},
    }


@router.get("/provider")
def read_provider(actor: PlatformAdmin, db: DB):
    return provider_view(db, actor)


@router.put("/provider")
def update_provider(data: ProviderUpdate, request: Request, actor: PlatformAdmin, db: DB):
    url = OPENAI_URL if data.kind == "openai" else data.base_url
    try:
        endpoint(url)
    except ProviderError as error:
        raise HTTPException(422, str(error)) from None
    lock_ai(db)
    old = configuration(db, None, "ai-provider")
    encrypted = stored_key(db, actor)
    if old["base_url"] != url and data.api_key is None and encrypted:
        raise HTTPException(422, "Enter a new API key when changing the provider endpoint")
    values = data.model_dump(mode="json", exclude={"api_key"})
    values["base_url"] = url
    if data.api_key is not None:
        secret = data.api_key.get_secret_value()
        if not re.fullmatch(r"[!-~]+", secret):
            raise HTTPException(422, "API keys must contain printable characters without spaces")
        encrypted = cipher.encrypt(secret)
    if data.enabled and not encrypted:
        raise HTTPException(422, "Enter an API key before enabling the provider")
    save_shared(db, "ai-provider", values, encrypted)
    if data.api_key is not None or any(
        old[field] != values[field] for field in ("base_url", "kind", "enabled")
    ):
        save_shared(db, "ai-connection", {"status": "untested", "models": []})
    audit(db, request.state.correlation, "platform.ai_provider_saved", "platform", actor)
    return provider_view(db, actor)


@router.post("/provider/import")
def import_provider(request: Request, actor: PlatformAdmin, db: DB):
    """Explicitly copy only the current administrator's legacy AI configuration."""
    lock_ai(db)
    if shared(db, "ai-provider"):
        raise HTTPException(409, "Platform AI configuration already exists")
    owner = candidate(db, actor)
    legacy = dict(
        db.execute(
            sa.select(
                candidate_versions.c.domain,
                candidate_versions.c.value,
            )
            .where(
                candidate_versions.c.candidate_id == owner,
                candidate_versions.c.domain.in_(["ai-provider", "ai-routing", "ai-budgets"]),
            )
            .distinct(candidate_versions.c.domain)
            .order_by(candidate_versions.c.domain, candidate_versions.c.version.desc())
        ).all()
    )
    secret = db.scalar(sa.select(credentials.c.encrypted_payload).where(key_filter(actor)))
    if not legacy.get("ai-provider") or not secret:
        raise HTTPException(404, "Your legacy AI provider and API key were not found")
    values = legacy["ai-provider"]
    try:
        endpoint(values["base_url"])
    except ProviderError as error:
        raise HTTPException(422, str(error)) from None
    save_shared(db, "ai-provider", values, secret)
    for domain in ("ai-routing", "ai-budgets"):
        if domain in legacy and not shared(db, domain):
            save_shared(db, domain, legacy[domain])
    audit(db, request.state.correlation, "platform.ai_provider_imported", "platform", actor)
    return provider_view(db, actor)


@router.delete("/provider", status_code=204)
def delete_provider(request: Request, actor: PlatformAdmin, db: DB):
    lock_ai(db)
    old = configuration(db, None, "ai-provider")
    save_shared(db, "ai-provider", {**old, "enabled": False})
    save_shared(db, "ai-connection", {"status": "untested", "models": []})
    audit(db, request.state.correlation, "platform.ai_credential_deleted", "platform", actor)


@router.post("/provider/test")
def test_provider(request: Request, actor: PlatformAdmin, db: DB):
    rate_limit(f"provider-test:{actor.user_id}", 10, 3600)
    lock_ai(db)
    provider = configuration(db, None, "ai-provider")
    secret = stored_key(db, actor)
    if not secret or not provider["enabled"]:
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
    save_shared(db, "ai-connection", result)
    audit(
        db,
        request.state.correlation,
        "ai.provider_tested",
        "platform",
        actor,
        details={"status": result["status"]},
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
