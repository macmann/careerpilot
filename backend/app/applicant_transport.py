"""Direct employer contract. No forwarded browser requests, cookies or credentials."""

import asyncio
import hashlib
import os
import re
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from app.lever import address, check

DOMAIN = "direct-employer"
PATTERN = r"https://((?:[a-z][a-z0-9-]{0,60}\.)+[a-z]{2,20})/jobs/([a-z0-9-]{1,80})/apply"


def gates():
    return {
        name: os.getenv("APPLICANT_" + name.upper()) == "true"
        for name in ("connect", "verified", "transfer", "submit", "autopilot")
    }


def pin(url, write=False):
    match = re.fullmatch(PATTERN, url)
    flags = gates()
    check(
        match and match[1] == os.getenv("APPLICANT_HOST") and flags["connect"] and flags["verified"]
    )
    check(not write or flags["transfer"] and flags["submit"])
    return address("APPLICANT_IPV4")


async def transport(url, ip, submission):
    check(ip == pin(url, submission is not None))
    host = urlsplit(url).hostname
    async with asyncio.timeout(7), httpx.AsyncHTTPTransport(retries=0, trust_env=False) as network:
        kwargs = {}
        if submission:
            fields, file = submission
            kwargs = {"data": fields, "files": {"resume": file}}
        req = httpx.Request(
            "POST" if submission else "GET",
            "https://" + ip + urlsplit(url).path,
            headers={"Host": host, "Accept": "text/html", "Accept-Encoding": "identity"},
            extensions={
                "sni_hostname": host,
                "timeout": dict.fromkeys(("connect", "read", "write", "pool"), 3),
            },
            **kwargs,
        )
        if submission:
            await req.aread()
            check(len(req.content) < 4 * 1024**2)
        response = await network.handle_async_request(req)
        try:
            check(
                response.status_code == 200
                and response.headers.get("content-type", "").lower() == "text/html; charset=utf-8"
                and response.headers.get("content-encoding", "identity") == "identity"
                and not any(k in response.headers for k in ("set-cookie", "location", "refresh"))
            )
            raw = bytearray()
            async for chunk in response.aiter_raw():
                check(len(raw) + len(chunk) <= 131072)
                raw.extend(chunk)
            return raw.decode("utf-8")
        finally:
            await response.aclose()


def request(url, ip, submission=None):
    try:
        html = asyncio.run(transport(url, ip, submission))
    except (httpx.HTTPError, OSError, TimeoutError, ValueError):
        raise HTTPException(503, "Employer unavailable") from None
    if not submission:
        return html, hashlib.sha256(html.encode()).hexdigest()
    slug = re.fullmatch(PATTERN, url)[2]
    receipt = re.fullmatch(
        r'<main data-job="'
        + slug
        + r'" data-receipt="([A-Za-z0-9_-]{8,80})">Application received</main>',
        html.strip(),
    )
    check(receipt)
    return receipt[1]
