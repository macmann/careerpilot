"""Document preparation through qualification, worker, approval and handoff."""

# ruff: noqa: F811
import hashlib
import json

import pytest
from test_assessment import OPTIONAL, import_job, provider_fixture, run_job, setup_candidate
from test_foundation import account, client, login, migrated  # noqa: F401

from app.cv_text import DOCX, PDF
from app.document_content import checked_selection, letter_plan
from app.document_render import TEMPLATES, inspect, render_docx, render_pdf
from app.document_worker import process

ROOT = "/api/v1"
BLOCKS = [
    ("title", "Léonie Müller"),
    ("section", "Professional experience"),
    ("body", "Monthly financial reporting · Universität Zürich"),
]


@pytest.mark.parametrize(
    "kind,mime,render", [("pdf", PDF, render_pdf), ("docx", DOCX, render_docx)]
)
def test_render_and_extract(kind, mime, render):
    document = render(BLOCKS, TEMPLATES["classic"], "de")
    validation = inspect(document, mime, BLOCKS, 5)
    assert validation


def test_factual_guard_and_cover_letter_policies():
    source = {"S1": {"text": "Bookkeeping"}}
    with pytest.raises(ValueError):
        checked_selection(
            {"claims": [{"evidence_id": "S1", "text": "Managed 35 accountants"}]}, source
        )
    assert letter_plan("disabled", "Cover letter is required.", "not_requested", False)["issue"]
    assert not letter_plan("disabled", "No cover letter is required.", "unknown", False)["issue"]
    assert letter_plan("when_accepted", "Cover letter is optional.", "unknown", None)["generate"]
    assert not letter_plan("mandatory_only", "Cover letter is optional.", "unknown", None)[
        "generate"
    ]


def qualified(client, account, monkeypatch):
    headers, skill, _ = setup_candidate(client, account)
    provider_fixture(monkeypatch, skill, OPTIONAL)
    job = import_job(client, headers, OPTIONAL)
    _, detail = run_job(client, headers, job)
    assert detail["state"] == "qualified", detail
    original = render_docx(BLOCKS, TEMPLATES["classic"], "de")
    response = client.post(
        ROOT + "/profile/cv", headers=headers, files={"file": ("profile.docx", original, DOCX)}
    )
    assert response.status_code == 201, response.text
    result = client.post(
        ROOT + "/profile/knowledge/personal",
        headers=headers,
        json={"value": {"full_name": "Léonie Müller", "email": "leonie@example.com"}},
    )
    assert result.is_success, result.text
    monkeypatch.setattr("app.document_api.publish", lambda _: True)
    return headers, job, original


def prepare(client, headers, job, **options):
    response = client.post(
        f"{ROOT}/jobs/{job}/documents/prepare",
        headers=headers,
        json={"letter_requirement": "not_requested", **options},
    )
    assert response.status_code == 202, response.text
    identifier = response.json()["id"]
    process.run(identifier)
    report = client.get(f"{ROOT}/documents/runs/{identifier}").json()["report"]
    assert report["items"], report
    return report


def test_generation_approval_cache_and_stale_handoff(client, account, monkeypatch):
    headers, job, _ = qualified(client, account, monkeypatch)
    calls = []

    def fixture(url, key, path, timeout, payload):
        context = json.loads(payload["messages"][1]["content"])
        assert "leonie@example.com" not in json.dumps(context)
        calls.append(context["kind"])
        return {
            "choices": [{"message": {"content": json.dumps({"claims": context["evidence"][:1]})}}]
        }

    monkeypatch.setattr("app.candidate_jobs.provider_request", fixture)
    settings = {
        "cv_level": "moderate",
        "allowed_changes": ["summary"],
        "ai_consent": True,
        "cover_letter": "always",
        "include_contact": False,
    }
    response = client.put(ROOT + "/preferences/documents", headers=headers, json=settings)
    assert response.is_success, response.text
    report = prepare(client, headers, job)
    item = report["items"][0]
    assert item["state"] == "awaiting_approval", client.get(
        f"{ROOT}/application-packages/{item.get('package_id')}"
    ).text
    assert calls == ["cv", "letter"]
    path = f"{ROOT}/application-packages/{item['package_id']}"
    package = client.get(path).json()
    assert client.get(path + "/handoff").status_code == 409
    for doc in package["documents"].values():
        assert {file["format"] for file in doc["artifacts"]} == {"pdf", "docx"}
        for file in doc["artifacts"]:
            download = client.get(
                f"{ROOT}/documents/versions/{doc['id']}/download", params={"format": file["format"]}
            )
            assert download.status_code == 200
            assert hashlib.sha256(download.content).hexdigest() == file["sha256"]
            if file["format"] == "pdf":
                preview = client.get(
                    f"{ROOT}/documents/versions/{doc['id']}/download",
                    params={"format": "pdf", "preview": True},
                )
                assert preview.headers["content-disposition"].startswith("inline;")
                assert "no-store" in preview.headers["cache-control"]
                assert preview.content == download.content
        result = client.post(
            f"{ROOT}/documents/versions/{doc['id']}/approve", headers=headers, json={}
        )
        assert result.is_success, result.text
    assert client.get(path + "/handoff").json()["quality"] == "passed"
    assert prepare(client, headers, job)["items"][0]["package_reused"]
    assert len(calls) == 2
    assert client.put(
        ROOT + "/preferences/documents",
        headers=headers,
        json={**settings, "cv_template": "compact"},
    ).is_success
    assert client.get(path + "/handoff").status_code == 409
    rerender = prepare(client, headers, job)
    assert rerender["ai_calls"] == 0 and rerender["items"][0]["render_reuse"] == 1
    assert client.put(
        ROOT + "/preferences/professional-threshold", headers=headers, json={"minimum": 99}
    ).is_success
    response = client.post(f"{ROOT}/jobs/{job}/documents/prepare", headers=headers, json={})
    assert response.status_code == 409
    login(client, account()[0])
    assert client.get(path).status_code == 404


def test_original_exact_bytes_and_attestation(client, account, monkeypatch):
    headers, job, original = qualified(client, account, monkeypatch)
    preferences = {"cv_level": "disabled", "formats": ["docx"], "require_cv_review": False}
    assert client.put(ROOT + "/preferences/documents", headers=headers, json=preferences).is_success
    report = prepare(client, headers, job)
    assert report["ai_calls"] == 0 and report["items"][0]["state"] == "requires_review", report
    assert client.put(
        ROOT + "/preferences/documents",
        headers=headers,
        json={**preferences, "attest_original_cv": True},
    ).is_success
    item = prepare(client, headers, job)["items"][0]
    assert item["state"] == "ready", item
    handoff = client.get(f"{ROOT}/application-packages/{item['package_id']}/handoff").json()
    artifact = handoff["documents"]["cv"]["artifacts"][0]
    assert client.get(artifact["download"]).content == original


def test_bounded_repair_and_candidate_revision(client, account, monkeypatch):
    headers, job, _ = qualified(client, account, monkeypatch)
    calls = []

    def fixture(url, key, path, timeout, payload):
        context = json.loads(payload["messages"][1]["content"])
        claim = dict(context["evidence"][0])
        calls.append(claim["evidence_id"])
        if len(calls) == 1:
            claim["text"] = "Native German and 25 years as CFO"
        return {"choices": [{"message": {"content": json.dumps({"claims": [claim]})}}]}

    monkeypatch.setattr("app.candidate_jobs.provider_request", fixture)
    assert client.put(
        ROOT + "/preferences/documents",
        headers=headers,
        json={
            "allowed_changes": ["summary"],
            "ai_consent": True,
            "max_repair_attempts": 1,
        },
    ).is_success
    report = prepare(client, headers, job)
    assert report["ai_calls"] == 2, report
    path = f"{ROOT}/application-packages/{report['items'][0]['package_id']}"
    package = client.get(path).json()
    identifier = package["documents"]["cv"]["id"]
    document = f"{ROOT}/documents/versions/{identifier}"
    version = client.get(document).json()
    assert version["provenance"]["repair_attempts"] == 1
    assert "Native German" not in version["rendered_text"]
    assert client.post(document + "/approve", headers=headers, json={}).is_success
    assert client.get(path + "/handoff").is_success
    claim = version["content"]["claims"][0]
    selection = {"evidence_id": claim["evidence_id"], "text": claim["text"]}
    bad = client.post(
        document + "/edit", headers=headers, json={"claims": [{**selection, "text": "German C2"}]}
    )
    assert bad.status_code == 422, bad.text
    edit = client.post(document + "/edit", headers=headers, json={"claims": [selection]})
    assert edit.status_code == 202, edit.text
    assert client.get(path + "/handoff").status_code == 409
    process.run(edit.json()["id"])
    replacement = client.get(f"{ROOT}/application-packages?job_id={job}").json()[0]
    assert replacement["status"] == "awaiting_approval"
    assert replacement["documents"]["cv"]["id"] != identifier
    assert client.get(document).json()["approval"] == "approved"


@pytest.mark.parametrize("batch_number", range(5), ids=lambda number: f"batch-{number + 1}")
def test_twenty_vacancy_batch_and_warm_cache(client, account, monkeypatch, batch_number):
    headers, job, _ = qualified(client, account, monkeypatch)
    ids = [job]
    for index in range(1, 20):
        imported = client.post(
            ROOT + "/jobs/import-url",
            headers=headers,
            json={
                "title": f"Analyst role {index}",
                "employer": f"Fixture company {index}",
                "source_url": f"https://www.linkedin.com/jobs/view/{600 + index}",
                "description": f"Monthly financial reporting is required.\n{OPTIONAL}\nFixture batch {batch_number + 1}.",
            },
        )
        assert imported.is_success, imported.text
        item = imported.json()["job_id"]
        _, assessed = run_job(client, headers, item)
        assert assessed["state"] == "qualified"
        ids.append(item)
    settings = {
        "max_batch": 20,
        "cover_letter": "always",
        "ai_consent": True,
        "max_ai_calls": 20,
        "require_cv_review": False,
        "require_letter_review": False,
    }
    assert client.put(ROOT + "/preferences/documents", headers=headers, json=settings).is_success

    def fixture(url, key, path, timeout, payload):
        context = json.loads(payload["messages"][1]["content"])
        return {
            "choices": [{"message": {"content": json.dumps({"claims": context["evidence"][:1]})}}],
            "usage": {"total_tokens": 99},
        }

    monkeypatch.setattr("app.candidate_jobs.provider_request", fixture)
    for expected in [20, 0]:
        queued = client.post(
            f"{ROOT}/documents/batch-prepare",
            headers=headers,
            json={"job_ids": ids, "letter_requirement": "optional"},
        )
        assert queued.status_code == 202, queued.text
        identifier = queued.json()["id"]
        process.run(identifier)
        report = client.get(f"{ROOT}/documents/runs/{identifier}").json()["report"]
        assert report["status"] == "completed", report
        assert report["ai_calls"] == expected
        assert len(report["items"]) == 20
        assert all(item["package_reused"] == (expected == 0) for item in report["items"])
        print(f"Batch AI calls {expected}, duration {report['duration_ms']} ms")
    usage = client.get(f"{ROOT}/documents/statistics").json()
    assert usage["provider_attempts"] == 20
    assert usage["reported_tokens"] == 1980


def test_long_unicode_documents_preserve_text():
    blocks = [("title", "Léonie Müller"), ("section", "Berufserfahrung")]
    blocks += [
        ("body", f"Block {line} · Universität Zürich und Finanzberichterstattung. " * 4)
        for line in range(65)
    ]
    pdf = render_pdf(blocks, TEMPLATES["compact"], "de")
    result = inspect(pdf, PDF, blocks, 15)
    assert 1 < result["pages"] <= 15
    with pytest.raises(ValueError, match="page preference"):
        inspect(pdf, PDF, blocks, 1)
    docx = render_docx(blocks, TEMPLATES["compact"], "de")
    assert inspect(docx, DOCX, blocks)["readable"] is True


def test_automatic_floor_and_pause_cancel_queued_work(client, account, monkeypatch):
    headers, job, _ = qualified(client, account, monkeypatch)
    published = []
    monkeypatch.setattr("app.document_worker.publish", published.append)
    settings = {"preparation_mode": "automatic_above_score", "preparation_minimum_score": 99}
    assert client.put(ROOT + "/preferences/documents", headers=headers, json=settings).is_success
    run_job(client, headers, job, "recalculate-eligibility")
    assert not published
    assert client.put(
        ROOT + "/preferences/documents",
        headers=headers,
        json={**settings, "preparation_minimum_score": 93},
    ).is_success
    run_job(client, headers, job, "recalculate-eligibility")
    assert len(published) == 1
    assert client.put(ROOT + "/preferences/documents", headers=headers, json={}).is_success
    process.run(str(published[0]))
    run = client.get(f"{ROOT}/documents/runs/{published[0]}").json()["report"]
    assert run["status"] == "cancelled" and run["ai_calls"] == 0
    assert client.get(ROOT + "/application-packages").json() == []
