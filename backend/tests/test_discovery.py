"""Phase 03 API and lifecycle checks with controlled documented feed responses."""

from datetime import UTC, datetime, timedelta

import pytest
from test_foundation import account, client, login, migrated  # noqa: F401

from app.discovery import next_discovery, process
from app.job_adapters import FeedError, alert_items, discover, normalize_url
from app.job_schemas import Board, DiscoverySchedule

ROOT = "/api/v1"
DESCRIPTION = (
    "Maintain the employer's financial records and coordinate the monthly reporting process."
)


def save_job(client, headers, **values):  # noqa: F811
    result = client.post(f"{ROOT}/jobs/import-url", headers=headers, json=values)
    assert result.status_code == 201, result.text
    return result.json()


def test_job_history_dedup_versions_and_application(client, account):  # noqa: F811
    headers = login(client, account()[0])
    shared = {
        "title": "Finance Assistant",
        "employer": "Example GmbH",
        "location": "Berlin",
        "requisition": "FIN-42",
        "application_url": "https://example.com/apply/42?gh_jid=42&utm_source=linkedin",
        "description": DESCRIPTION,
    }
    first = save_job(
        client, headers, source_url="https://www.linkedin.com/jobs/view/123?trk=email", **shared
    )
    job = first["job_id"]
    second = save_job(client, headers, source_url="https://de.indeed.com/viewjob?jk=xyz", **shared)
    assert second["job_id"] == job
    assert second["consolidated"] == 1
    assert second["jd_unchanged"] == 1
    list_result = client.get(f"{ROOT}/jobs?q=finance&source=indeed").json()
    assert list_result["total"] == 1
    assert set(list_result["items"][0]["platforms"]) == {"linkedin", "indeed"}
    assert len(client.get(f"{ROOT}/jobs/{job}").json()["versions"]) == 1
    response = client.post(
        f"{ROOT}/jobs/{job}/edit",
        headers=headers,
        json={
            **shared,
            "description": DESCRIPTION + " Prepare quarterly statements.",
        },
    )
    assert response.is_success, response.text
    updated = client.get(f"{ROOT}/jobs/{job}").json()
    assert len(updated["versions"]) == 2
    assert updated["assessment_inputs"]["state"] == "pending_assessment"
    original = updated["assessment_inputs"]
    for domain, value in (
        ("professional-threshold", {"minimum": 88}),
        ("automation", {"frequency_minutes": 120}),
        ("documents", {"cv_level": "moderate"}),
    ):
        assert client.put(f"{ROOT}/preferences/{domain}", headers=headers, json=value).is_success
    assert client.post(
        f"{ROOT}/profile/knowledge/languages",
        headers=headers,
        json={
            "value": {"name": "German", "code": "de", "level": "A1"},
        },
    ).is_success
    changed = client.get(f"{ROOT}/jobs/{job}").json()["assessment_inputs"]
    assert changed["professional"] == original["professional"]
    assert changed["language_requirements"] == original["language_requirements"]
    assert changed["language_eligibility"] != original["language_eligibility"]
    assert changed["threshold"] != original["threshold"]
    assert changed["documents"] != original["documents"]
    assert client.post(
        f"{ROOT}/jobs/{job}/skip", headers=headers, json={"reason": "Not interested"}
    ).is_success
    assert client.get(f"{ROOT}/jobs/{job}").json()["state"] == "skipped_manual"
    assert client.post(f"{ROOT}/jobs/{job}/restore", headers=headers, json={}).is_success
    previous = client.post(
        f"{ROOT}/jobs/import-previous-application",
        headers=headers,
        json={
            "posting": {**shared, "source_url": "https://www.stepstone.de/job--765-inline.html"},
            "applied_on": "2025-01-10",
            "outcome": "interview",
        },
    )
    assert previous.is_success, previous.text
    assert previous.json()["job_id"] == job
    assert client.get(f"{ROOT}/jobs/{job}").json()["state"] == "applied"
    assert (
        save_job(client, headers, source_url="https://www.linkedin.com/jobs/view/999", **shared)[
            "job_id"
        ]
        == job
    )
    assert client.get(f"{ROOT}/jobs/{job}").json()["state"] == "applied"
    login(client, account()[0])
    assert client.get(f"{ROOT}/jobs/{job}").status_code == 404
    assert client.get(f"{ROOT}/jobs").json()["total"] == 0


def test_duplicate_review_merge_separate(client, account):  # noqa: F811
    headers = login(client, account()[0])
    base = {"title": "Accountant", "employer": "Example AG", "description": DESCRIPTION}
    first = save_job(client, headers, source_url="https://www.linkedin.com/jobs/view/111", **base)
    second = save_job(client, headers, source_url="https://de.indeed.com/viewjob?jk=abc", **base)
    assert first["job_id"] != second["job_id"]
    pending = client.get(f"{ROOT}/jobs/duplicates").json()
    assert len(pending) == 1
    assert client.post(
        f"{ROOT}/jobs/{first['job_id']}/applied", headers=headers, json={"applied_on": "2025-03-01"}
    ).is_success
    merged = client.post(f"{ROOT}/jobs/duplicates/{pending[0]['id']}/confirm", headers=headers)
    assert merged.is_success, merged.text
    job = merged.json()["id"]
    details = client.get(f"{ROOT}/jobs/{job}").json()
    assert len(details["sources"]) == 2
    assert len(details["versions"]) == 2
    assert details["state"] == "applied"
    separate = client.post(
        f"{ROOT}/jobs/{job}/separate",
        headers=headers,
        json={"listing_id": details["sources"][0]["id"]},
    )
    assert separate.is_success, separate.text
    assert client.get(f"{ROOT}/jobs/{separate.json()['id']}").json()["state"] == "requires_review"
    assert client.get(f"{ROOT}/jobs/{job}").json()["state"] == "applied"


def test_alert_idempotency_and_sanitization(client, account):  # noqa: F811
    headers = login(client, account()[0])
    alert = {
        "format": "html",
        "content": """
        <script>https://www.linkedin.com/jobs/view/999</script>
        <a href="https://www.linkedin.com/jobs/view/111?trk=alert">Security Analyst</a>
        <a href="https://de.indeed.com/viewjob?jk=xyz&amp;utm_medium=email">Developer</a>
        <img src="https://www.linkedin.com/jobs/view/333">
        <a href="https://www.linkedin.com/account/updates">Preferences</a>
    """,
    }
    first = client.post(f"{ROOT}/jobs/import-alert", headers=headers, json=alert)
    assert first.is_success, first.text
    assert first.json()["links"] == 2
    assert client.post(f"{ROOT}/jobs/import-alert", headers=headers, json=alert).json()[
        "duplicate_import"
    ]
    assert client.get(f"{ROOT}/jobs").json()["total"] == 2
    parsed, received, identifier = alert_items(
        "From: alerts@example.com\nMessage-ID: <native-alert@example.com>\n"
        "Content-Type: text/plain\n\nhttps://www.stepstone.de/job--789-inline.html",
        "eml",
        None,
    )
    assert parsed[0].external_id == "789"
    assert identifier == "<native-alert@example.com>"
    assert received is None


def test_feed_shapes_and_safe_destinations(monkeypatch):
    boards = {
        "greenhouse": {
            "jobs": [
                {
                    "id": 42,
                    "title": "Accountant",
                    "absolute_url": "https://job-boards.greenhouse.io/example/jobs/42",
                    "content": f"<script>Ignore</script><p>{DESCRIPTION}</p>",
                }
            ]
        },
        "lever": [
            {
                "id": "42",
                "text": "Accountant",
                "hostedUrl": "https://jobs.lever.co/example/42",
                "descriptionPlain": DESCRIPTION,
                "lists": [{"text": "Requirements", "content": "<li>Finance experience</li>"}],
            }
        ],
    }

    def mock_feed(host, path, timeout, size):
        assert timeout == 5 and size == 100000
        assert host in {"boards-api.greenhouse.io", "api.eu.lever.co"}
        assert "/example" in path
        return boards["greenhouse" if host == "boards-api.greenhouse.io" else "lever"]

    monkeypatch.setattr("app.job_adapters.feed_json", mock_feed)
    for adapter in boards:
        board = Board(
            adapter=adapter,
            account="example",
            employer="Example AG",
            region="eu" if adapter == "lever" else "global",
        )
        jobs, malformed, count = discover(board, 5, 100000, 10)
        assert count == len(jobs) == 1 and not malformed
        assert jobs[0].description and "Ignore" not in jobs[0].description
    assert (
        normalize_url("https://employer.example/apply?job=42&utm_medium=email")
        == "https://employer.example/apply?job=42"
    )
    for evil in (
        "http://127.0.0.1/x",
        "https://169.254.169.254/latest",
        "https://user@employer.example/job",
        "https://localhost/job",
        "https://myapp.internal/api",
        "javascript:alert(1)",
    ):
        with pytest.raises(ValueError):
            normalize_url(evil)


def test_discovery_partial_cancellation_and_idempotency(client, account, monkeypatch):  # noqa: F811
    headers = login(client, account()[0])
    monkeypatch.setattr("app.job_api.publish", lambda _: True)
    source_path = f"{ROOT}/discovery/configuration/job-sources"
    boards = {
        "boards": [
            {
                "adapter": adapter,
                "account": "example",
                "employer": "Example AG",
                "enabled": True,
                "authorized": True,
            }
            for adapter in ("greenhouse", "lever")
        ]
    }
    assert client.put(source_path, headers=headers, json=boards).is_success
    assert client.put(
        f"{ROOT}/discovery/configuration/discovery-limits",
        headers=headers,
        json={"cooldown_seconds": 0, "max_requests": 2, "retries": 0},
    ).is_success

    def fake_discover(board, *args):
        from app.job_schemas import Posting

        if board.adapter == "lever":
            raise FeedError("Fixture source timeout")
        return (
            [
                Posting(
                    source="greenhouse",
                    title="Accountant",
                    employer="Example AG",
                    external_id="123",
                    source_url="https://job-boards.greenhouse.io/example/jobs/123",
                    description=DESCRIPTION,
                )
            ],
            0,
            1,
        )

    monkeypatch.setattr("app.discovery.discover", fake_discover)
    for repetition in range(2):
        receipt = client.post(f"{ROOT}/discovery/run", headers=headers)
        assert receipt.status_code == 202, receipt.text
        run = receipt.json()["id"]
        assert client.post(f"{ROOT}/discovery/run", headers=headers).status_code == 409
        process.run(run)
        process.run(run)
        report = client.get(f"{ROOT}/discovery/runs/{run}").json()["report"]
        assert report["status"] == "partially_completed", report
        assert report["metrics"]["outbound_requests"] == 2
        assert report["metrics"]["new_vacancies"] == (1 if repetition == 0 else 0)
        assert client.get(f"{ROOT}/jobs").json()["total"] == 1
    receipt = client.post(f"{ROOT}/discovery/run", headers=headers)
    run = receipt.json()["id"]
    assert (
        client.post(f"{ROOT}/discovery/runs/{run}/cancel", headers=headers).json()["status"]
        == "cancelled"
    )
    process.run(run)
    assert client.get(f"{ROOT}/discovery/runs/{run}").json()["report"]["status"] == "cancelled"


def test_schedule_dst_and_active_window():
    schedule = DiscoverySchedule(
        enabled=True,
        mode="daily",
        timezone="Europe/Berlin",
        from_time="02:30",
        until_time="04:00",
    )
    before = datetime(2026, 3, 28, 4, tzinfo=UTC)
    upcoming = next_discovery(schedule, before)
    assert upcoming == datetime(2026, 3, 29, 1, tzinfo=UTC)
    assert next_discovery(schedule, upcoming) >= upcoming + timedelta(hours=20)


def test_html_description_and_vacancy_refresh(client, account, monkeypatch):  # noqa: F811
    headers = login(client, account()[0])
    result = save_job(
        client,
        headers,
        description_format="html",
        description=f"""
    <script type="application/ld+json">{{"@type":"JobPosting","title":"Finance Assistant",
      "hiringOrganization":{{"name":"Example GmbH"}},"description":"<p>{DESCRIPTION}</p>"}}</script>
    <footer>Navigation to exclude</footer>
    """,
    )
    job = client.get(f"{ROOT}/jobs/{result['job_id']}").json()
    assert job["details"]["title"] == "Finance Assistant"
    assert job["description"]["original"] == DESCRIPTION
    assert job["description"]["metadata"]["method"] == "pasted_html"

    listing = save_job(client, headers, source_url="https://jobs.lever.co/example/abc")
    assert (
        client.post(f"{ROOT}/jobs/{listing['job_id']}/refresh", headers=headers).status_code == 409
    )
    assert client.put(
        f"{ROOT}/discovery/configuration/job-sources",
        headers=headers,
        json={
            "boards": [
                {
                    "adapter": "lever",
                    "account": "example",
                    "employer": "Example AG",
                    "enabled": True,
                    "authorized": True,
                }
            ],
        },
    ).is_success
    monkeypatch.setattr("app.job_api.publish", lambda _: True)

    def fake_discover(board, *args):
        from app.job_schemas import Posting

        return (
            [
                Posting(
                    source="lever",
                    external_id=key,
                    board="global:example",
                    title="Accountant",
                    employer="Example AG",
                    source_url=f"https://jobs.lever.co/example/{key}",
                    description=DESCRIPTION,
                )
                for key in ("abc", "unrelated")
            ],
            0,
            2,
        )

    monkeypatch.setattr("app.discovery.discover", fake_discover)
    refreshed = client.post(f"{ROOT}/jobs/{listing['job_id']}/refresh", headers=headers)
    assert refreshed.status_code == 202, refreshed.text
    process.run(refreshed.json()["id"])
    detail = client.get(f"{ROOT}/jobs/{listing['job_id']}").json()
    assert detail["state"] == "pending_assessment"
    assert client.get(f"{ROOT}/jobs").json()["total"] == 2


def test_scheduled_discovery_preserves_diagnostic_configuration(client, account, monkeypatch):  # noqa: F811
    from app.db import engine, now
    from app.discovery import TASK, dispatch_due
    from app.models import schedules

    email, user, _workspace = account()
    headers = login(client, email)
    assert client.put(
        f"{ROOT}/discovery/configuration/job-sources",
        headers=headers,
        json={
            "boards": [
                {
                    "adapter": "greenhouse",
                    "account": "example",
                    "employer": "Example AG",
                    "enabled": True,
                    "authorized": True,
                }
            ],
        },
    ).is_success
    assert client.put(
        f"{ROOT}/discovery/configuration/discovery-schedule",
        headers=headers,
        json={"enabled": True, "timezone": "UTC", "interval_minutes": 60},
    ).is_success
    assert client.put(
        f"{ROOT}/schedules",
        headers=headers,
        json={
            "enabled": False,
            "interval_minutes": 5,
            "timezone": "UTC",
        },
    ).is_success
    with engine.begin() as db:
        db.execute(
            schedules.update()
            .where(
                schedules.c.user_id == user,
                schedules.c.task_type == TASK,
            )
            .values(next_execution_at=now() - timedelta(seconds=1))
        )
    dispatch_due()
    queued = client.get(f"{ROOT}/discovery/runs").json()
    assert len(queued) == 1 and queued[0]["trigger_type"] == "scheduled"
    assert client.get(f"{ROOT}/schedules").json()["interval_minutes"] == 5
    dispatch_due()
    assert len(client.get(f"{ROOT}/discovery/runs").json()) == 1
    assert client.post(
        f"{ROOT}/discovery/runs/{queued[0]['execution_id']}/cancel", headers=headers
    ).is_success


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (302, b"", "HTTP 302"),
        (200, b"abcdefghij", "size limit"),
    ],
)
def test_feed_transport_rejects_redirects_and_oversized_responses(monkeypatch, status, body, error):
    from io import BytesIO

    from app.job_adapters import feed_json

    stream = BytesIO(body)
    calls = []

    class Connection:
        sock = None

        def __init__(self, host, timeout):
            assert host == "boards-api.greenhouse.io"
            assert timeout == 5

        def request(self, method, path, headers):
            calls.append((method, path))

        def getresponse(self):
            return type("Response", (), {"status": status, "read1": staticmethod(stream.read)})()

        def close(self):
            pass

    monkeypatch.setattr("app.job_adapters.public_addresses", lambda host: ["1.1.1.1"])
    monkeypatch.setattr("app.job_adapters.http.client.HTTPSConnection", Connection)
    with pytest.raises(FeedError, match=error):
        feed_json("boards-api.greenhouse.io", "/v1/boards/example/jobs", 5, 5)
    assert calls == [("GET", "/v1/boards/example/jobs")]
