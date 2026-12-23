"""Upgrade, profile evidence visibility and duplicate dispatch with disposable records."""

# ruff: noqa: F811
from uuid import UUID, uuid4

import sqlalchemy as sa
from test_assessment import OPTIONAL, ROOT, import_job, provider_fixture, run_job, setup_candidate
from test_foundation import account, client, migrated  # noqa: F401

from app.assessment_models import decisions
from app.assessment_store import current_inputs, view
from app.assessment_worker import process, select_jobs
from app.db import engine
from app.job_models import vacancies
from app.models import facts


def test_history_and_coverage(client, account, monkeypatch):
    headers, skill, _ = setup_candidate(client, account)
    identifier = import_job(client, headers, OPTIONAL)
    calls = provider_fixture(monkeypatch, skill, OPTIONAL)
    with engine.begin() as db:
        job = (
            db.execute(sa.select(vacancies).where(vacancies.c.id == UUID(identifier)))
            .mappings()
            .one()
        )
        owner = job.candidate_id
        inputs = current_inputs(db, owner, job)
        db.execute(
            decisions.insert().values(
                candidate_id=owner,
                job_id=job.id,
                jd_id=inputs["jd"].id,
                fingerprint=str(uuid4()),
                inputs={"policy": inputs["legacy_key"]},
                result={"score": 3},
                outcome="skipped_low_match",
            )
        )
        old = view(db, owner, job)
        assert not old["current"] and old["method_changed"]
        assert job.id not in select_jobs(db, owner, [], "", 10, automatic=True)
        for i in range(3):
            db.execute(
                facts.insert().values(
                    candidate_id=owner,
                    section="employment",
                    status="pending",
                    value={
                        "company": f"Example {i}",
                        "title": "Analyst",
                        "responsibilities": "Confidential quarterly reporting and automation",
                    },
                )
            )
    url = ROOT + "/jobs/" + identifier
    first = client.post(url + "/assess", headers=headers)
    assert first.status_code == 202, first.text
    assert client.post(url + "/assess", headers=headers).status_code == 409
    process.run(first.json()["id"])
    detail = client.get(url + "/assessment").json()
    assert detail["current"] and detail["state"] == "requires_review", detail
    assert detail["decision"]["result"]["provisional"]
    assert detail["coverage"]["excluded"] == 3 and detail["coverage"]["counts"]["employment"] == 0
    assert "Confidential" not in str(calls) and len(calls) == 3
    with engine.begin() as db:
        db.execute(
            facts.update()
            .where(facts.c.candidate_id == owner, facts.c.status == "pending")
            .values(status="rejected")
        )
    assert not client.get(url + "/assessment").json()["current"]
    report, detail = run_job(client, headers, identifier)
    assert detail["state"] == "qualified" and report["ai_calls"] == 0
    assert len(client.get(url + "/assessment-history").json()) == 3
    assert client.get(url).json()["candidate_status"] == "qualified"
    assert client.get(ROOT + "/jobs").json()["items"][0]["candidate_status"] == "qualified"


def test_assistance_is_bounded_and_extractive(monkeypatch):
    from app import candidate_jobs, gmail
    from app.integration_schemas import IntegrationSettings
    from app.job_schemas import Posting

    assert not IntegrationSettings().allow_ai_alert_title_parsing
    job = Posting(
        title="Business Analyst – Example AG – Hamburg",
        source_url="https://linkedin.com/jobs/view/100",
    )
    monkeypatch.setattr(candidate_jobs, "plan", lambda *_: {"max_output_tokens": 4000})
    monkeypatch.setattr("app.ai_provider.stored_key", lambda *_: gmail.cipher.encrypt("synthetic"))
    answer = {"title": "Business Analyst", "employer": "Other AG", "location": "Hamburg"}

    def infer(*args, **kwargs):
        assert args[4]["max_output_tokens"] == 300 and args[4]["fallback"] is None
        assert kwargs["allowance"] == {"calls": 1, "tokens": 0}
        assert args[-1][1] == {"role": "user", "content": job.title}
        return kwargs["validate"](answer), "synthetic"

    monkeypatch.setattr(candidate_jobs, "infer", infer)
    assert gmail.assisted_title(None, None, None, job) == job
    answer["employer"] = "Example AG"
    repaired = gmail.assisted_title(None, None, None, job)
    assert repaired.extraction == "assisted" and repaired.source_url == job.source_url
    assert repaired.employer == "Example AG" and repaired.location == "Hamburg"
