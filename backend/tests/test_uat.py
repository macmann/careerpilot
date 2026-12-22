"""UX-06 controlled contracts. No live credentials or employer calls."""

# ruff: noqa: F811
import json
import resource
import time

import pytest
from test_assessment import OPTIONAL, ROOT, SKILL, provider_fixture, run_job, setup_candidate
from test_foundation import account, client, migrated  # noqa: F401

from app import candidate_jobs
from app.assessment_schemas import JobRequirements
from app.candidate_schemas import Certification, Education, Employment
from app.job_adapters import alert_items
from app.structured import OutputError, decode


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("October, 2026", "2026-10"),
        ("Jan 2024", "2024-01"),
        ("2015", "2015"),
        ("29. Februar 2024", "2024-02-29"),
        ("März 2021", "2021-03"),
        ("Oct, 2026", "2026-10"),
        ("2020-05-06", "2020-05-06"),
    ],
)
def test_dates(raw, expected):
    record = Employment(company="AG", title="B", start=raw, end="Present")
    assert record.start == expected and record.current and record.end is None
    assert Education(institution="U", qualification="B", completion=raw).completion == expected
    assert Certification(name="A", issued=raw).issued == expected


@pytest.mark.parametrize("raw", ["02/03/2024", "2021-02-29", "2024-15", "2020-12"])
def test_ranges(raw):
    with pytest.raises(ValueError):
        Employment(company="AG", title="B", start="2021", end=raw)


def test_cards():
    jobs, *_ = alert_items(
        """<li><a href="https://linkedin.com/jobs/view/42">Analyst</a>
    <p>Employer: Example AG</p><p>Standort: Berlin</p><p>Salary: EUR 50000-60000/year</p></li>
    <li><a href="https://indeed.de/viewjob?jk=ab">Manager</a><p>Firma: Other</p><p>Excerpt: Short</p></li>
    <li><a href="https://stepstone.de/job--33-inline.html">Engineer</a></li>""",
        "html",
        None,
        "Employer: Wrong",
    )
    a, b, c = jobs
    assert a.employer == "Example AG" and a.salary_max == 60000 and a.location == "Berlin"
    assert b.employer == "Other" and b.location is None and b.description_status == "partial"
    assert c.employer is None


@pytest.mark.parametrize(
    ("choice", "kind"),
    [
        ({"finish_reason": "length"}, "truncated"),
        ({"message": {"refusal": "private"}}, "refused"),
        ({"message": {"content": "{"}}, "invalid_json"),
        ({"message": {"content": "{}"}}, "schema"),
        (
            {"message": {"content": '{"professional":[{"category":"private"}],"additional":[]}'}},
            "schema",
        ),
        ({}, "envelope"),
    ],
)
def test_safe_failures(choice, kind):
    with pytest.raises(OutputError) as err:
        decode({"choices": [choice]}, JobRequirements.model_validate)
    assert err.value.category == kind and "private" not in str(err.value)


@pytest.mark.parametrize("model", ["gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra"])
def test_repair(client, account, monkeypatch, model):
    h, skill, _ = setup_candidate(client, account)
    assert client.put(
        ROOT + "/integrations/ai/provider",
        headers=h,
        json={"enabled": True, "api_key": "fixture-key", "default_model": model},
    ).is_success
    job = client.post(
        ROOT + "/jobs/import-url",
        headers=h,
        json={"source_url": "https://linkedin.com/jobs/view/100", "title": "Analyst"},
    ).json()["job_id"]
    provider_fixture(monkeypatch, skill, OPTIONAL)
    report, _ = run_job(client, h, job)
    assert report["business_status"] == "blocked" and report["ai_calls"] == 0
    data = {
        "source_url": "https://linkedin.com/jobs/view/100",
        "description": SKILL + " " + OPTIONAL + "\nLocation: Berlin",
    }
    path = f"{ROOT}/jobs/{job}"
    edit = client.post(path + "/edit", headers=h, json=data)
    assert edit.is_success, edit.text
    vacancy = client.get(path).json()
    assert vacancy["details"]["location"] == "Berlin" and not vacancy["details"].get("employer")
    answer = candidate_jobs.provider_request
    sizes = []

    def respond(*args):
        payload = args[-1]
        sizes.append(len(json.dumps(payload).encode()))
        assert payload["model"] == model and payload["response_format"]["json_schema"]["strict"]
        if len(sizes) == 1:
            return {
                "choices": [{"message": {"content": "{}"}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 8,
                    "completion_tokens_details": {"reasoning_tokens": 5},
                    "total_tokens": 18,
                },
            }
        if len(sizes) == 2:
            assert "Previous validation" in payload["messages"][-1]["content"]
        return answer(*args)

    monkeypatch.setattr(candidate_jobs, "provider_request", respond)
    start = time.monotonic()
    report, detail = run_job(client, h, job)
    assert report["ai_calls"] == 4 and detail["state"] == "qualified", (report, detail)
    assert detail["run"]["item"]["state"] == "qualified"
    print(
        "CONTROL",
        model,
        round(time.monotonic() - start, 3),
        report["duration_ms"],
        sizes,
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )


def test_language_evidence():
    from app.assessment_rules import EvidenceError, evidence_requirements
    from app.assessment_schemas import LanguageRequirement

    for quote in ("German is optional.", "English B2 is required.", "German is required."):
        language = LanguageRequirement(
            language="German",
            code="de",
            description="German",
            necessity="mandatory",
            level="B2",
            evidence=quote,
        )
        with pytest.raises(EvidenceError):
            evidence_requirements([language], quote, "L")


def test_recover_valid_cache_after_invalid_fresh_output(client, account, monkeypatch):
    from test_assessment import import_job

    headers, skill, _ = setup_candidate(client, account)
    job = import_job(client, headers, OPTIONAL)
    provider_fixture(monkeypatch, skill, OPTIONAL)
    assert run_job(client, headers, job)[1]["state"] == "qualified"
    provider_fixture(monkeypatch, skill, OPTIONAL, fabricated=True)
    report, status = run_job(client, headers, job, "reassess")
    assert report["items"][0]["category"] == "evidence" and status["state"] == "requires_review"
    report, status = run_job(client, headers, job)
    assert report["ai_calls"] == 0 and status["state"] == "qualified"
    assert not client.get(ROOT + "/assessment-reviews").json()


def test_partial_paste_and_source_separation(client, account):
    from test_foundation import login

    h = login(client, account()[0])
    path = ROOT + "/jobs"
    alert = '<article><a href="https://linkedin.com/jobs/view/101">Finance</a><p itemprop="hiringOrganization">First AG</p><p>Excerpt: A long excerpt by itself is insufficient for automatic assessment of this role.</p></article><article><a href="https://indeed.de/viewjob?jk=456">Manager</a><p>Employer: Second</p></article>'
    response = client.post(
        path + "/import-alert", headers=h, json={"content": alert, "format": "html"}
    )
    assert response.is_success, response.text
    job = path + "/" + response.json()["jobs"][0]
    partial = client.get(job).json()
    assert partial["details"]["employer"] == "First AG"
    assert not partial["description"]["metadata"]["complete"]
    assert partial["enrichment"]["state"] == "retrieval_unavailable"
    description = "Employer: Secondary AG\nEmployment type: Full time\nLanguages: German\n" + SKILL
    response = client.post(job + "/edit", headers=h, json={"description": description})
    assert response.is_success, response.text
    current = client.get(job).json()
    assert (
        current["description"]["metadata"]["complete"]
        and current["description"]["original"] == description
    )
    assert current["details"]["employer"] == "First AG"
    assert current["details"]["employment_type"] == "Full time"
    assert current["details"]["language_requirements"] == "German"
    assert not current["enrichment"]
    assert job.removeprefix(ROOT) not in client.get(ROOT + "/agent/action-required").text
