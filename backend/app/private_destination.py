"""One deployment-pinned HTTPS test document. No browser-originated proxy requests."""

import asyncio
import hashlib
import ipaddress
import os
import re
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from app.db import config
from app.private_grants import DESTINATION, OFFLINE


def approved_ip():
    host = urlsplit(DESTINATION).hostname
    own = urlsplit(config.app_base_url).hostname
    try:
        address = ipaddress.IPv4Address(os.getenv("PRIVATE_BROWSER_IPV4", ""))
    except ValueError:
        raise HTTPException(403, "Destination disabled") from None
    if (
        os.getenv("PRIVATE_BROWSER_EGRESS_VERIFIED") != "true"
        or not re.fullmatch("[0-9a-f]{64}", os.getenv("PRIVATE_BROWSER_SHA256", ""))
        or not host
        or not own
        or host == own
        or host.endswith(
            ("." + own, ".internal", ".localhost", ".local", ".test", ".invalid", ".jobrovo.online")
        )
        or host == "jobrovo.online"
        or not address.is_global
        or address.is_multicast
        or address.is_reserved
        or address in ipaddress.ip_network("192.0.0.0/24")
        or address in ipaddress.ip_network("192.88.99.0/24")
        or address == ipaddress.IPv4Address("168.63.129.16")
    ):
        raise HTTPException(403, "Destination disabled")
    return str(address)


async def fetch():
    target = urlsplit(DESTINATION)
    # Connect to the pre-approved numeric address. Only TLS SNI and Host use the name.
    url = f"https://{approved_ip()}{target.path}"
    async with (
        asyncio.timeout(4),
        httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=3) as client,
        client.stream(
            "GET",
            url,
            headers={"Host": target.hostname, "Accept-Encoding": "identity"},
            extensions={"sni_hostname": target.hostname},
        ) as response,
    ):
        if (
            response.status_code != 200
            or response.headers.get("content-encoding", "identity") != "identity"
            or response.headers.get("content-type", "").split(";")[0] != "text/html"
        ):
            raise ValueError
        result = bytearray()
        async for chunk in response.aiter_raw():
            result.extend(chunk)
            if len(result) > 2048:
                raise ValueError
        if not result or hashlib.sha256(result).hexdigest() != os.getenv("PRIVATE_BROWSER_SHA256"):
            raise ValueError
        return result.decode("ascii")


def document():
    if DESTINATION == OFFLINE:
        return None
    try:
        return asyncio.run(fetch())
    except (ValueError, httpx.HTTPError, TimeoutError):
        raise HTTPException(503, "Approved display check unavailable") from None
