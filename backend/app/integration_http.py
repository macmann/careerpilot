"""Bounded TLS transport used by authorized discovery integrations."""

import http.client
import json
import socket
from time import monotonic
from urllib.parse import urlsplit

from app.ai_provider import ProviderError, public_addresses
from app.job_adapters import normalize_url


class IntegrationError(Exception):
    def __init__(self, status, message, retry_after=None):
        self.status = status
        self.retry_after = retry_after
        super().__init__(message)


def endpoint(value):
    try:
        # Validate separately so identity-bearing query strings remain unchanged on the wire.
        normalize_url(value)
        split = urlsplit(value)
        if split.scheme != "https" or split.fragment or not split.hostname:
            raise ValueError
        return split
    except ValueError:
        raise IntegrationError(
            "configuration_error", "Use a public HTTPS endpoint without credentials"
        ) from None


def request(
    url, method="GET", headers=None, body=None, timeout=8, maximum=2 * 1024**2, event_id=None
):
    target = endpoint(url)
    connection = http.client.HTTPSConnection(target.hostname, timeout=timeout)
    deadline = monotonic() + timeout

    def remaining():
        value = deadline - monotonic()
        if value <= 0:
            raise TimeoutError
        return value

    try:
        addresses = public_addresses(target.hostname)

        def connect(_address, timeout, source_address):
            for address in addresses:
                try:
                    return socket.create_connection(
                        (address, 443), min(timeout, remaining()), source_address
                    )
                except OSError:
                    continue
            raise OSError("Remote service unreachable")

        connection._create_connection = connect
        path = (target.path or "/") + (f"?{target.query}" if target.query else "")
        connection.request(method, path, body=body, headers=headers or {})
        stream = connection.sock
        if stream:
            stream.settimeout(remaining())
        response = connection.getresponse()
        if response.status >= 300:
            status = {
                401: "authentication_required",
                403: "authorization_restricted",
                404: "not_found",
                429: "rate_limited",
            }.get(response.status, "temporarily_unavailable")
            after = response.getheader("Retry-After")
            delay = (
                min(int(after), 3600)
                if after and after.isascii() and after.isdigit() and len(after) < 10
                else None
            )
            raise IntegrationError(status, f"Remote service returned HTTP {response.status}", delay)
        data = bytearray()
        sse = "text/event-stream" in response.getheader("Content-Type", "")
        event = []
        while len(data) < maximum:
            left = remaining()
            if stream:
                stream.settimeout(left)
            size = min(maximum + 1 - len(data), 65536)
            chunk = response.readline(size) if sse else response.read1(size)
            if not chunk:
                break
            data.extend(chunk)
            if sse and chunk.startswith(b"data:"):
                event.append(chunk[5:].strip())
            elif sse and not chunk.strip() and event:
                payload = json.loads(b"\n".join(event))
                if isinstance(payload, dict) and payload.get("id") == event_id:
                    return payload, dict(response.getheaders())
                event.clear()
        if len(data) >= maximum:
            raise IntegrationError(
                "temporarily_unavailable", "Remote response exceeded the size limit"
            )
        if sse:
            raise IntegrationError(
                "temporarily_unavailable", "Remote event stream ended without a response"
            )
        return bytes(data), dict(response.getheaders())
    except (
        OSError,
        ValueError,
        UnicodeError,
        RecursionError,
        http.client.HTTPException,
        ProviderError,
    ):
        raise IntegrationError(
            "temporarily_unavailable", "Remote connection or response could not be validated"
        ) from None
    finally:
        connection.close()


def json_body(data):
    if isinstance(data, dict):
        return data
    try:
        return json.loads(data)
    except (TypeError, ValueError, RecursionError):
        raise IntegrationError(
            "temporarily_unavailable", "Provider returned an invalid JSON response"
        ) from None
