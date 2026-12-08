"""Execution adapters. Only fixed, controlled test services are enabled here."""

from hashlib import sha256
from typing import Protocol
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.db import config
from app.document_store import file_integrity, file_row
from app.storage import storage

FIXTURE_ENDPOINT = "http://application-browser:8090"


def selected_artifacts(manifest):
    for kind in ("cv", "letter"):
        if document := manifest["documents"].get(kind):
            yield (
                kind,
                next(
                    artifact
                    for artifact in document["artifacts"]
                    if artifact["file_id"] == document["upload_file_id"]
                ),
            )


def sent_files(manifest):
    return [
        {"kind": kind, "filename": item["filename"], "sha256": item["sha256"]}
        for kind, item in selected_artifacts(manifest)
    ]


def fixture_reference(body, run_id, manifest):
    vacancy = urlsplit(manifest["destination"]["url"]).path.rsplit("/", 1)[-1]
    expected = [file["sha256"] for file in sent_files(manifest)]
    if (
        body.get("execution_id") != str(run_id)
        or body.get("vacancy") != vacancy
        or body.get("artifact_sha256") != expected
    ):
        raise ValueError("Receipt does not match the execution")
    return str(UUID(body["confirmation"]))


class FixtureAuthenticationRequired(Exception):
    """The portal rejected preparation before any submission was sent."""


class Adapter(Protocol):
    def submit(self, run_id, manifest, documents) -> str: ...
    def lookup(self, run_id, manifest) -> str | None: ...


class ControlledPortal:
    def __init__(self, path):
        self.path = path

    def transmit(self, path, run_id, manifest, documents, session_id=None, options=None):
        vacancy = urlsplit(manifest["destination"]["url"]).path.rsplit("/", 1)[-1]
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                FIXTURE_ENDPOINT + path,
                data={
                    "execution_id": str(run_id),
                    "vacancy": vacancy,
                    "adaptive_contact": str(manifest["method"] == "fixture_adaptive").lower(),
                    **({"session_id": str(session_id), **options} if session_id else {}),
                    **manifest["identity"],
                    **(
                        {"profile_id": manifest["_fixture_profile"]}
                        if "_fixture_profile" in manifest
                        else {}
                    ),
                    "interview_available": str(manifest["screening"]["answer"]["value"]).lower(),
                },
                files=documents,
                headers={"Authorization": f"Bearer {config.app_secret_key.get_secret_value()}"},
            )
            if (
                response.status_code == 409
                and response.json().get("detail") == "fixture_authentication_required"
            ):
                raise FixtureAuthenticationRequired
            response.raise_for_status()
            return response.json()

    def submit(self, run_id, manifest, documents):
        return fixture_reference(
            self.transmit(self.path, run_id, manifest, documents), run_id, manifest
        )

    def prepare(self, run_id, manifest, documents, session_id, options):
        return self.transmit(
            "/v1/browser-prepare", run_id, manifest, documents, session_id, options
        )["state"]

    def lookup(self, run_id, manifest):
        with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
            response = client.get(
                f"{FIXTURE_ENDPOINT}/v1/receipts/{run_id}",
                headers={"Authorization": f"Bearer {config.app_secret_key.get_secret_value()}"},
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return fixture_reference(response.json(), run_id, manifest)


ADAPTERS: dict[str, Adapter] = {
    "fixture_api": ControlledPortal("/v1/apply"),
    "fixture_playwright": ControlledPortal("/v1/browser-apply"),
    "fixture_adaptive": ControlledPortal("/v1/browser-apply"),
}


def approved_uploads(db, actor, manifest):
    documents = []
    for kind, item in selected_artifacts(manifest):
        row = file_row(db, actor, UUID(item["file_id"]))
        if not file_integrity(row, item):
            raise HTTPException(409, "An approved artifact no longer matches its checksum")
        with storage.open(row.storage_key) as source:
            data = source.read(item["size"] + 1)
        if len(data) != item["size"] or sha256(data).hexdigest() != item["sha256"]:
            raise HTTPException(409, "The approved artifact changed")
        documents.append((kind, (item["filename"], data, row.mime_type)))
    return documents


def prepare_adaptive(manifest, controls, session_id, options):
    vacancy = urlsplit(manifest["destination"]["url"]).path.rsplit("/", 1)[-1]
    layout = "multistep" if vacancy.startswith("multistep") else "contact"
    with httpx.Client(timeout=40, follow_redirects=False, trust_env=False) as client:
        response = client.post(
            FIXTURE_ENDPOINT + "/v1/adaptive-prepare",
            json={
                "layout": layout,
                "session_id": str(session_id),
                "slow_fixture": vacancy.startswith("slow-"),
                **controls,
                **options,
            },
            headers={"Authorization": f"Bearer {config.app_secret_key.get_secret_value()}"},
        )
        response.raise_for_status()
        result = response.json()
        if result.get("state") in {"paused", "takeover"}:
            return result
        expected_steps = 1 if layout == "contact" else 2
        if result.get("steps") != expected_steps:
            return {"state": "blocked", "steps": 0}
        if result.get("state") != ("prepared" if layout == "contact" else "needs_input"):
            return {"state": "blocked", "steps": 0}
        return result
