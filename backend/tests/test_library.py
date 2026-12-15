"""Document library regressions with synthetic uploads and a controlled AI transport."""

# ruff: noqa: F811
import io
import json
import shutil
from decimal import Decimal
from uuid import UUID
from zipfile import ZipFile

import pytest
import sqlalchemy as sa
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas
from test_applications import MANUAL, action, prepare_application, ready_package
from test_foundation import account, client, login, migrated  # noqa: F401

from app import candidate_jobs
from app.db import engine
from app.document_extract import PDF, PNG
from app.document_local import run_local
from app.models import ai_usage
from app.package_support import relevant, requested_documents

ROOT = "/api/v1/profile/documents"
STATEMENT = "Professional certification in Scrum issued by Synthetic Training"


def pdf(text=STATEMENT):
    result = io.BytesIO()
    document = canvas.Canvas(result, invariant=1)
    document.drawString(50, 750, text)
    document.save()
    return result.getvalue()


def scan(text="Synthetic Scrum Certificate"):
    image = Image.new("RGB", (850, 200), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 32)
    ImageDraw.Draw(image).text((32, 54), text, font=font, fill="black")
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def upload(
    client,
    headers,
    content=None,
    filename="certificate.pdf",
    mime=PDF,
    category="certification",
    **fields,
):
    response = client.post(
        ROOT,
        headers=headers,
        files={"file": (filename, pdf() if content is None else content, mime)},
        data={"category": category, **fields},
    )
    assert response.status_code == 201, response.text
    return response.json()


def run(client, headers, identifier, monkeypatch, **payload):
    monkeypatch.setattr(candidate_jobs, "publish", lambda _: True)
    response = client.post(f"{ROOT}/{identifier}/process", headers=headers, json=payload)
    assert response.status_code == 202, response.text
    queued = response.json()
    candidate_jobs.process.run(queued["id"])
    return client.get(f"{ROOT}/{identifier}").json(), queued["id"]


def test_private_upload_validation_checksum_text_and_retention(client, account, monkeypatch):
    first, _, _ = account(role="user")
    second, _, _ = account(role="user")
    owner = login(client, first)
    stale_pdf = client.post(
        ROOT, headers=owner, files={"file": ("bad.pdf", b"%PDF-1.4\nbroken", PDF)}
    )
    assert stale_pdf.status_code == 415
    disguised = client.post(ROOT, headers=owner, files={"file": ("bad.png", pdf(), PNG)})
    assert disguised.status_code == 415
    monkeypatch.setattr("app.storage.config.max_upload_size_mb", 1)
    oversized = client.post(
        ROOT, headers=owner, files={"file": ("large.pdf", b"%PDF-" + b"0" * (1024**2), PDF)}
    )
    assert oversized.status_code == 413
    first_doc = upload(client, owner)
    assert upload(client, owner) == {**first_doc, "duplicate": True}
    identifier = first_doc["id"]
    initial, local_run = run(client, owner, identifier, monkeypatch)
    assert initial["quality"] == "digital"
    assert initial["status"] == "extracted"
    repeat = client.post(f"{ROOT}/{identifier}/process", headers=owner, json={})
    assert repeat.json()["id"] == local_run
    assert STATEMENT in client.get(f"{ROOT}/{identifier}/text").json()["pages"][0]["text"]
    assert client.get(f"{ROOT}/{identifier}/download").content == pdf()
    assert client.get(f"{ROOT}/{identifier}/download?preview=true").status_code == 415
    assert client.get(f"{ROOT}?q=certificate&category=certification").json()[0]["id"] == identifier

    outsider = login(client, second)
    assert upload(client, outsider)["id"] != identifier
    for suffix in ("", "/text", "/download", "/download?preview=true"):
        assert client.get(f"{ROOT}/{identifier}{suffix}").status_code == 404
    assert client.post(f"{ROOT}/{identifier}/process", headers=outsider, json={}).status_code == 404
    assert (
        client.get("/api/v1/profile/export").json()["supporting_documents"][0]["id"] != identifier
    )

    owner = login(client, first)
    assert client.post(f"{ROOT}/{identifier}/archive", headers=owner).status_code == 200
    assert client.get(f"{ROOT}?archived=true").json()[0]["status"] == "archived"
    assert client.delete(f"{ROOT}/{identifier}", headers=owner).status_code == 204
    assert client.get(f"{ROOT}/{identifier}/download").status_code == 404


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Requires local Tesseract")
def test_image_preview_and_scanned_ocr(client, account, monkeypatch, tmp_path):
    headers = login(client, account(role="user")[0])
    image = scan()
    identifier = upload(client, headers, image, "scan.png", PNG)["id"]
    saved = client.put(
        f"{ROOT}/{identifier}",
        headers=headers,
        json={"title": "Scanned certificate", "category": "certification", "language": "en"},
    )
    assert saved.status_code == 200, saved.text
    preview = client.get(f"{ROOT}/{identifier}/download?preview=true")
    assert preview.content == image and preview.headers["content-disposition"] == "inline"
    assert "sandbox" in preview.headers["content-security-policy"]
    item, _ = run(client, headers, identifier, monkeypatch)
    assert item["quality"] == "review", item
    assert "Scrum Certificate" in client.get(f"{ROOT}/{identifier}/text").json()["pages"][0]["text"]
    scanned_pdf = tmp_path / "scanned.pdf"
    Image.open(io.BytesIO(image)).convert("RGB").save(scanned_pdf, "PDF")
    result = run_local(scanned_pdf, PDF, local=True, languages="eng", timeout=30)
    assert result["pages"][0]["method"] == "ocr"
    assert "Scrum Certificate" in result["pages"][0]["text"]


def test_german_scanned_certificate_uses_requested_ocr_language(tmp_path):
    import subprocess

    tesseract = shutil.which("tesseract")
    if tesseract is None:
        pytest.skip("Requires local Tesseract")
    languages = subprocess.run(
        [tesseract, "--list-langs"], check=True, capture_output=True, text=True, timeout=5
    ).stdout.splitlines()
    if "deu" not in languages:
        pytest.skip("Requires German Tesseract language data")
    scanned = tmp_path / "de-certificate.pdf"
    Image.open(io.BytesIO(scan("Prüfungszeugnis Deutsch B2"))).convert("RGB").save(scanned, "PDF")
    result = run_local(scanned, PDF, local=True, languages="deu", timeout=30)
    assert result["pages"][0]["method"] == "ocr"
    assert "Prüfungszeugnis Deutsch B2" in result["pages"][0]["text"].strip()


def configure_ai(client, account, monkeypatch):
    admin = login(client, account()[0])
    configured = client.put(
        "/api/v1/integrations/ai/provider",
        headers=admin,
        json={
            "enabled": True,
            "default_model": "synthetic-document-model",
            "api_key": "test-key",
        },
    )
    assert configured.is_success, configured.text
    budget = client.put(
        "/api/v1/preferences/ai-budgets",
        headers=admin,
        json={
            "global_daily_requests": 1000,
            "pricing": {
                "synthetic-document-model": {"input_per_million": 1, "output_per_million": 2}
            },
        },
    )
    assert budget.is_success, budget.text
    calls = []

    def fixture(_url, _key, _path, _timeout, payload):
        calls.append(payload["model"])
        extract = "section_schemas" in json.loads(payload["messages"][-1]["content"])
        result = (
            {
                "facts": [
                    {
                        "section": "certifications",
                        "value": {
                            "name": "Scrum",
                            "issuer": "Synthetic Training",
                            "issued": "2021",
                        },
                        "page": 1,
                        "excerpt": STATEMENT,
                        "uncertainty": "",
                    }
                ]
            }
            if extract
            else {"category": "certification", "issuer": "Synthetic Training"}
        )
        return {
            "choices": [{"message": {"content": json.dumps(result)}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 12, "total_tokens": 62},
        }

    monkeypatch.setattr(candidate_jobs, "provider_request", fixture)
    return admin, calls


def test_consented_shared_ai_conflicts_linking_and_reconfirmation(client, account, monkeypatch):
    _, calls = configure_ai(client, account, monkeypatch)
    email = account(role="user")[0]
    headers = login(client, email)
    identifier = upload(client, headers)["id"]
    assert (
        client.post(
            f"{ROOT}/{identifier}/process", headers=headers, json={"use_ai": True}
        ).status_code
        == 422
    )
    original = client.post(
        "/api/v1/profile/knowledge/certifications",
        headers=headers,
        json={"value": {"name": "Scrum", "issuer": "Synthetic Training", "issued": "2020"}},
    ).json()
    item, execution = run(client, headers, identifier, monkeypatch, use_ai=True, consent=True)
    assert item["status"] == "awaiting_verification", item
    assert item["ai_usage"]["tokens"] == 124
    assert Decimal(str(item["ai_usage"]["estimated_cost_usd"])) == Decimal("0.000148")
    assert len(calls) == 2
    assert item["proposals"][0]["matches"][0]["conflict"]
    href = f"{ROOT}/{identifier}/evidence/{item['proposals'][0]['id']}"
    assert client.post(href, headers=headers, json={"decision": "accept"}).status_code == 409
    assert (
        client.post(href, headers=headers, json={"decision": "defer"}).json()["status"]
        == "deferred"
    )
    facts = client.get("/api/v1/profile/knowledge/certifications").json()
    assert len(facts) == 1
    linked = client.post(
        href,
        headers=headers,
        json={"decision": "link", "fact_id": original["id"], "value": facts[0]["value"]},
    )
    assert linked.status_code == 200, linked.text
    assert client.get(f"{ROOT}/{identifier}").json()["status"] == "verified"
    again = client.post(
        f"{ROOT}/{identifier}/process", headers=headers, json={"use_ai": True, "consent": True}
    )
    assert again.json()["id"] == execution and len(calls) == 2
    with engine.begin() as db:
        tasks = db.scalars(
            sa.select(ai_usage.c.task).where(ai_usage.c.execution_id == UUID(execution))
        ).all()
        assert set(tasks) == {"document-classification", "document-evidence"}
    second = upload(client, headers, pdf(STATEMENT + " in Berlin."), filename="secondary.pdf")["id"]
    alternate, _ = run(client, headers, second, monkeypatch, use_ai=True, consent=True)
    alternate_url = f"{ROOT}/{second}/evidence/{alternate['proposals'][0]['id']}"
    assert (
        client.post(
            alternate_url,
            headers=headers,
            json={"decision": "link", "fact_id": original["id"], "value": facts[0]["value"]},
        ).status_code
        == 200
    )
    assert client.delete(f"{ROOT}/{identifier}", headers=headers).status_code == 409
    assert client.post(f"{ROOT}/{identifier}/archive", headers=headers).status_code == 200
    assert not client.get("/api/v1/profile/knowledge/certifications").json()[0][
        "reconfirmation_required"
    ]
    assert client.post(f"{ROOT}/{second}/archive", headers=headers).status_code == 200
    assert client.get("/api/v1/profile/knowledge/certifications").json()[0][
        "reconfirmation_required"
    ]
    login(client, account(role="user")[0])
    assert client.get(f"{ROOT}/{identifier}").status_code == 404


def test_cancel_reprocess_and_budget_preserve_original(client, account, monkeypatch):
    admin, calls = configure_ai(client, account, monkeypatch)
    assert (
        client.put(
            "/api/v1/preferences/ai-budgets", headers=admin, json={"global_daily_requests": 0}
        ).status_code
        == 200
    )
    headers = login(client, account(role="user")[0])
    identifier = upload(client, headers)["id"]
    monkeypatch.setattr(candidate_jobs, "publish", lambda _: True)
    queued = client.post(f"{ROOT}/{identifier}/process", headers=headers, json={}).json()
    assert client.post(f"{ROOT}/{identifier}/cancel", headers=headers).status_code == 200
    candidate_jobs.process.run(queued["id"])
    assert client.get(f"{ROOT}/{identifier}").json()["status"] == "cancelled"
    item, _ = run(client, headers, identifier, monkeypatch, use_ai=True, consent=True, force=True)
    assert item["status"] == "failed"
    assert "limit" in item["error"]
    assert calls == []
    assert client.get(f"{ROOT}/{identifier}/download").content == pdf()
    assert client.get(f"{ROOT}/{identifier}/text").json()["pages"]


def test_exact_support_package_download_and_authorization_invalidation(
    client, account, monkeypatch
):
    headers, job, package, master = ready_package(client, account, monkeypatch, MANUAL)
    path = f"/api/v1/application-packages/{package}/supporting"
    doc = upload(client, headers)["id"]
    email = client.get("/api/v1/auth/me").json()["email"]
    stranger = login(client, account(role="user")[0])
    wrong_doc = upload(client, stranger)["id"]
    headers = login(client, email)
    assert (
        client.put(
            path, headers=headers, json={"document_ids": [wrong_doc], "destination": MANUAL}
        ).status_code
        == 404
    )
    selected = client.put(
        path, headers=headers, json={"document_ids": [doc], "destination": MANUAL}
    )
    assert selected.status_code == 200, selected.text
    key = selected.json()["manifest_key"]
    assert client.get(f"{path}/archive").status_code == 409
    assert (
        client.post(f"{path}/approve", headers=headers, json={"manifest_key": "f" * 64}).status_code
        == 409
    )
    approved = client.post(f"{path}/approve", headers=headers, json={"manifest_key": key})
    assert approved.status_code == 200, approved.text
    response = client.get(f"{path}/archive")
    with ZipFile(io.BytesIO(response.content)) as archive:
        assert sorted(archive.read(name) for name in archive.namelist()) == sorted([pdf(), master])
    alternate = next(
        item["url"] for item in selected.json()["destinations"] if item["url"] != MANUAL
    )
    assert client.put(
        path, headers=headers, json={"document_ids": [doc], "destination": alternate}
    ).is_success
    assert client.get(f"{path}/archive").status_code == 409
    assert (
        client.post(f"{path}/approve", headers=headers, json={"manifest_key": key}).status_code
        == 409
    )
    saved = client.put(
        path, headers=headers, json={"document_ids": [doc], "destination": MANUAL}
    ).json()
    assert client.post(
        f"{path}/approve", headers=headers, json={"manifest_key": saved["manifest_key"]}
    ).is_success
    application = prepare_application(client, headers, job, package, MANUAL, method="manual")
    assert application["manifest"]["supporting"]["documents"][0]["id"] == doc
    assert action(client, headers, application, "approve").is_success
    assert client.put(
        f"{ROOT}/{doc}", headers=headers, json={"category": "certification", "title": "Renamed"}
    ).is_success
    assert client.get(f"{path}/archive").status_code == 409
    assert action(client, headers, application, "submit").status_code == 409
    assert client.delete(f"{ROOT}/{doc}", headers=headers).status_code == 409
    outsider = login(client, account(role="user")[0])
    assert client.get(path).status_code == 404
    assert (
        client.put(
            path, headers=outsider, json={"document_ids": [doc], "destination": MANUAL}
        ).status_code
        == 404
    )


def test_required_attachment_recommendation_to_manual_handoff(client, account, monkeypatch):
    headers, job, package, master = ready_package(
        client,
        account,
        monkeypatch,
        MANUAL,
        additional_requirements="You must attach your Scrum certification.",
        expected_package_state="awaiting_approval",
    )
    identifier = upload(client, headers, filename="Scrum certificate.pdf")["id"]
    unrelated = upload(
        client,
        headers,
        pdf("Synthetic academic diploma"),
        filename="Diploma.pdf",
        category="degree",
    )["id"]
    path = f"/api/v1/application-packages/{package}/supporting"
    options = client.get(path).json()
    available = {item["id"]: item for item in options["available"]}
    assert available[identifier]["recommendations"][0]["required"] is True
    assert available[unrelated]["recommendations"] == []
    incomplete = client.put(
        path, headers=headers, json={"document_ids": [], "destination": MANUAL}
    ).json()
    assert incomplete["missing"]
    assert (
        client.post(
            f"{path}/approve", headers=headers, json={"manifest_key": incomplete["manifest_key"]}
        ).status_code
        == 409
    )
    selected = client.put(
        path, headers=headers, json={"document_ids": [identifier], "destination": MANUAL}
    ).json()
    assert not selected["missing"]
    assert client.post(
        f"{path}/approve", headers=headers, json={"manifest_key": selected["manifest_key"]}
    ).is_success
    assert selected["total_size"] == len(master) + len(pdf())
    archive = client.get(f"{path}/archive")
    with ZipFile(io.BytesIO(archive.content)) as zipped:
        assert sorted(zipped.read(name) for name in zipped.namelist()) == sorted([pdf(), master])
    application = prepare_application(client, headers, job, package, MANUAL, method="manual")
    assert action(client, headers, application, "submit").status_code == 409
    assert action(client, headers, application, "approve").is_success
    assert action(client, headers, application, "submit").json()["state"] == "manual_handoff"
    assert action(client, headers, application, "submit").status_code == 409


def test_required_certification_wording_is_recognized():
    assert [
        (item["id"], item["required"])
        for item in requested_documents("You must attach your Scrum certification.")
    ] == [("certification", True)]


def test_document_requests_preserve_required_and_optional_wording():
    requests = requested_documents(
        "You must attach your university diploma. Please provide an optional language certificate. Scrum experience is preferred."
    )
    assert [(item["id"], item["required"]) for item in requests] == [
        ("education", True),
        ("language", False),
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Attach your professional certification. It is preferred.",
            [("certification", None, False)],
        ),
        ("You must submit a copy of your ITIL certification.", [("certification", "itil", True)]),
        ("PRINCE2 certification is required for this role.", []),
        ("You must hold a valid PMP certification.", []),
        (
            "You must attach your PMP and PRINCE2 certifications.",
            [
                ("certification", "prince2", True),
                ("certification", "pmp", True),
            ],
        ),
        (
            "Please include evidence of academic qualifications, if available.",
            [("education", None, False)],
        ),
        ("A university degree is mandatory.", []),
        ("Sie müssen Ihre PRINCE2-Zertifizierung beifügen.", [("certification", "prince2", True)]),
        ("Eine Scrum-Zertifizierung ist erforderlich.", []),
        ("Sie müssen das Abschlusszeugnis einreichen.", [("education", None, True)]),
        ("Bitte ein optionales Deutsch-Sprachzertifikat hochladen.", [("language", None, False)]),
        ("Ein Arbeitszeugnis muss eingereicht werden.", [("employment", None, True)]),
        (
            "You must attach PMP certification and an optional language certificate.",
            [("certification", "pmp", True), ("language", None, False)],
        ),
        ("Applicants must provide their ITIL certification.", [("certification", "itil", True)]),
        ("Bitte fügen Sie ein Arbeitszeugnis bei.", [("employment", None, False)]),
        ("You must hold an ITIL certification and upload your CV.", []),
        ("Sie müssen ein Arbeitszeugnis einreichen.", [("employment", None, True)]),
        (
            "You must submit the language certificate; do not attach employment references.",
            [("language", None, True)],
        ),
    ],
)
def test_attachment_wording_distinguishes_evidence_from_qualifications(text, expected):
    assert [
        (rule["id"], rule.get("credential"), rule["required"]) for rule in requested_documents(text)
    ] == expected


def test_named_certifications_match_their_own_candidate_attachments():
    prince2, pmp = requested_documents("You must attach your PRINCE2 and PMP certifications.")
    evidence = {
        "category": "certification",
        "title": "Professional credential",
        "filename": "PRINCE_2-foundation.pdf",
    }
    assert relevant(evidence, prince2)
    assert not relevant(evidence, pmp)
    pmp_evidence = {
        **evidence,
        "title": "Project Management Professional",
        "filename": "training.pdf",
    }
    assert not relevant(pmp_evidence, prince2)
    assert relevant(pmp_evidence, pmp)
    assert not relevant({**pmp_evidence, "category": "employment_reference"}, pmp)
    (alternative,) = requested_documents("You must attach your PMP or PRINCE2 certification.")
    assert (
        alternative["required"]
        and relevant(evidence, alternative)
        and relevant(pmp_evidence, alternative)
    )
    assert not relevant({**evidence, "filename": "unrelated-ITIL.pdf"}, alternative)

    separate = requested_documents("You must attach PMP and PRINCE2 certifications in PDF or DOCX.")
    assert {rule.get("credential") for rule in separate} == {"pmp", "prince2"}


def test_local_formats_and_minimized_ai_document_evidence(tmp_path):
    from app.document_extract import DOCX, JPEG
    from app.document_render import TEMPLATES, render_docx
    from app.library_processing import ai_pages, verified_proposals

    word = tmp_path / "synthetic.docx"
    word.write_bytes(render_docx([("paragraph", STATEMENT)], TEMPLATES["classic"], "en"))
    result = run_local(word, DOCX, local=True)
    assert STATEMENT in result["pages"][0]["text"]
    image = tmp_path / "synthetic.jpg"
    Image.open(io.BytesIO(scan())).convert("RGB").save(image, "JPEG")
    assert run_local(image, JPEG) == {}
    unsafe = tmp_path / "unsafe.docx"
    with ZipFile(unsafe, "w") as archive:
        archive.writestr("../outside.xml", "untrusted")
    with pytest.raises(ValueError, match="malformed"):
        run_local(unsafe, DOCX)

    pages = [
        {
            "page": 1,
            "text": "Date of birth: 1990-01-01\nEnglish exam score 87\nemail: person@example.com",
        }
    ]
    sampled = ai_pages(pages)
    assert sampled == [{"page": 1, "text": "English exam score 87"}]
    proposed = {
        "facts": [
            {
                "section": "languages",
                "value": {"name": "English", "level": "C1", "score": "87"},
                "page": 1,
                "excerpt": "English exam score 87",
            }
        ]
    }
    assert verified_proposals(proposed, "language", sampled, pages)[0][1]["level"] == "unknown"
