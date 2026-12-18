"""Lever EU Postings v0. Only one reviewed accountless contract and one address."""

import asyncio
import ipaddress
import json
import os
import re
from urllib.parse import quote

import httpx
from fastapi import HTTPException

HOST = "api.eu.lever.co"
PATTERN = r"https://jobs\.eu\.lever\.co/([a-z0-9][a-z0-9-]{0,62})/([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})/apply"
CONTRACT = "lever-eu-name-email-resume-v1"


def check(ok):
    if not ok:
        raise HTTPException(
            409,
            "This posting cannot be submitted through JobRovo. Review the current plan or use manual handoff.",
        )


def gates():
    return {
        name: os.getenv("LEVER_" + name.upper()) == "true"
        for name in ("connect", "verified", "transfer", "submit")
    }


def address(variable="LEVER_IPV4"):
    try:
        ip = ipaddress.IPv4Address(os.getenv(variable, ""))
    except ValueError:
        check(False)
    check(
        ip.is_global
        and not ip.is_reserved
        and not ip.is_multicast
        and str(ip) != "168.63.129.16"
        and not str(ip).startswith(("192.0.0.", "192.88.99."))
    )
    return str(ip)


def endpoint(url):
    m = re.fullmatch(PATTERN, url)
    check(m)
    return "/v0/postings/" + m[1] + "/" + m[2]


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs))
    return result


async def transport(ip, path, submission):
    # Direct TLS to a deployment pin. No proxy environment, redirect or cookie jar reuse.
    # httpcore transport avoids client-level logging of the provider's query key.
    async with asyncio.timeout(7), httpx.AsyncHTTPTransport(retries=0, trust_env=False) as network:
        kwargs = {}
        if submission:
            key, fields, file = submission
            path += "?key=" + quote(key, safe="")
            kwargs = {"data": fields, "files": {"resume": file}}
        req = httpx.Request(
            "POST" if submission else "GET",
            "https://" + ip + path,
            headers={"Host": HOST, "Accept": "application/json", "Accept-Encoding": "identity"},
            extensions={
                "sni_hostname": HOST,
                "timeout": {"connect": 3, "read": 3, "write": 3, "pool": 3},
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
                and response.headers.get("content-type", "").split(";")[0] == "application/json"
                and response.headers.get("content-encoding", "identity") == "identity"
            )
            raw = bytearray()
            async for chunk in response.aiter_raw():
                check(len(raw) + len(chunk) <= 262144)
                raw.extend(chunk)
            return json.loads(raw, object_pairs_hook=unique)
        finally:
            await response.aclose()


def request(url, ip, submission=None):
    permissions = gates()
    check(permissions["connect"] and permissions["verified"] and ip == address())
    if submission:
        check(permissions["submit"] and permissions["transfer"])
    try:
        result = asyncio.run(transport(ip, endpoint(url), submission))
        check(isinstance(result, dict))
        if submission:
            ref = result.get("applicationId")
            check(
                result.get("ok") is True
                and isinstance(ref, str)
                and re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", ref)
            )
            return ref
        check(result.get("id") == url.split("/")[-2] and result.get("applyUrl") == url)
        return result
    except Exception:  # noqa: BLE001 - never propagate transport errors with a credential URL
        raise HTTPException(409, "Lever could not verify this operation") from None
