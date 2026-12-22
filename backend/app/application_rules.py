"""Destination classification and exact submission manifest construction."""

import ipaddress
import re
from urllib.parse import parse_qsl, unquote, urlsplit, urlunsplit

from fastapi import HTTPException

from app.application_screening import fixture_screening
from app.candidate import fingerprint
from app.document_api import handoff
from app.job_store import application_identity
from app.security import Actor

FIXTURE_HOST = "applications.careerpilot.test"
FIXTURE_PATH = re.compile(r"/jobs/[A-Za-z0-9_-]{1,60}\Z")
PROVIDERS = {
    "greenhouse": ("greenhouse.io", "greenhouse.com"),
    "lever": ("lever.co",),
    "personio": ("personio.de", "personio.com"),
    "linkedin": ("linkedin.com",),
    "indeed": ("indeed.com", "indeed.de"),
    "stepstone": ("stepstone.de", "stepstone.com"),
}


def normalize_destination(value):
    if (
        not value
        or len(value) > 2000
        or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in unquote(value))
        or "\\" in unquote(value)
    ):
        return None
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        if parts.scheme != "https" or parts.username is not None or parts.password is not None:
            return None
        if parts.port not in {None, 443} or not re.fullmatch(r"[a-z0-9.-]+", host):
            return None
        if any(
            not label or label.startswith("-") or label.endswith("-") for label in host.split(".")
        ):
            return None
        if host != FIXTURE_HOST and (
            "." not in host
            or host.endswith((".localhost", ".local", ".internal", ".test"))
            or re.fullmatch(r"(?:[\d.]+|0x[\da-f]+)", host)
        ):
            return None
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            return None
    except (ValueError, UnicodeError):
        return None
    return urlunsplit(("https", host, parts.path or "/", parts.query, ""))


def provider_for(host):
    if host == "forms.jobrovo.invalid":
        return "synthetic"
    if host == FIXTURE_HOST:
        return "fixture"
    for provider, domains in PROVIDERS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return provider
    return "external"


def destinations_for(data, fixture_enabled):
    choices = {}
    vacancy = data["vacancy"]
    entries = [vacancy, *data["destinations"]]
    for entry in entries:
        for field in ("application_url", "source_url"):
            url = normalize_destination(entry.get(field))
            if not url:
                continue
            parts = urlsplit(url)
            provider = provider_for(parts.hostname)
            if provider == "fixture" and (
                not fixture_enabled or parts.query or not FIXTURE_PATH.fullmatch(parts.path)
            ):
                continue
            methods = ["manual"]
            if provider == "fixture":
                methods = (
                    ["fixture_playwright"]
                    if parts.path.startswith("/jobs/auth-")
                    else ["fixture_api", "fixture_playwright", "fixture_adaptive"]
                )
            choices.setdefault(
                url,
                {
                    "url": url,
                    "provider": provider,
                    "methods": methods,
                    "source": "application_link"
                    if field == "application_url"
                    else "vacancy_listing",
                },
            )
    supporting = data.get("supporting")
    if supporting:
        return [
            {**choice, "methods": ["manual"]}
            for choice in choices.values()
            if choice["url"] == supporting["destination"] and choice["provider"] != "fixture"
        ]
    return list(choices.values())


def application_manifest(
    db, actor: Actor, package_id, job_id, destination, method, fixture_enabled, answer=None
):
    data = handoff(package_id, actor, db)
    if data["job_id"] != job_id:
        raise HTTPException(422, "Select a package prepared for this vacancy")
    if not data["vacancy"].get("employer"):
        raise HTTPException(409, "Confirm the employer before application preparation")
    choices = destinations_for(data, fixture_enabled)
    selected = next((choice for choice in choices if choice["url"] == destination), None)
    if not selected or method not in selected["methods"]:
        raise HTTPException(
            409, "This destination does not authorize the selected application method"
        )
    if (
        selected["provider"] == "fixture"
        and method != "fixture_adaptive"
        and not urlsplit(destination).path.startswith("/jobs/auth-")
    ):
        # Preserve the manifest hashes of Phase 06 fixture approvals.
        selected = {**selected, "methods": ["fixture_api", "fixture_playwright"]}
    docs = {}
    for kind, document in data["documents"].items():
        docs[kind] = {
            "id": str(document["id"]),
            "artifacts": [
                {
                    key: item[key]
                    for key in ("file_id", "filename", "format", "sha256", "size", "download")
                }
                for item in document["artifacts"]
            ],
        }
    fields = (
        fixture_screening(db, data["candidate_id"], answer, data["vacancy"].get("employer"))
        if method != "manual"
        else {}
    )
    if fields:
        for document in docs.values():
            artifacts = document["artifacts"]
            upload = next((item for item in artifacts if item["format"] == "pdf"), artifacts[0])
            document["upload_file_id"] = upload["file_id"]
    return {
        **fields,
        "package_id": str(package_id),
        "job_id": str(job_id),
        "jd_id": str(data["jd_id"]),
        "assessment_id": str(data["assessment_id"]),
        "destination": selected,
        "method": method,
        "documents": docs,
        **(
            {
                "supporting": {
                    "revision": data["supporting"]["revision"],
                    "manifest_key": data["supporting"]["manifest_key"],
                    "documents": data["supporting"]["documents"],
                }
            }
            if data.get("supporting")
            else {}
        ),
        "title": data["vacancy"].get("title"),
        "employer": data["vacancy"].get("employer"),
    }


def destination_key(url, job_id):
    parts = urlsplit(url)
    provider = provider_for(parts.hostname)
    host = parts.hostname
    query = parts.query
    path = parts.path.rstrip("/")
    if provider in {"greenhouse", "lever", "personio", "linkedin"}:
        query = sorted(
            (key, value)
            for key, value in parse_qsl(query, keep_blank_values=True)
            if not key.startswith("utm_") and key not in {"gh_src", "trk"}
        )
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        host = "job-boards.greenhouse.io"
    if provider == "lever" and path.endswith("/apply"):
        path = path.removesuffix("/apply")
    if application_identity(url) is None:
        return fingerprint([str(job_id), host, path, query])
    return fingerprint([host, path, query])
