"""Controlled REST, MCP, OAuth and mail synchronization contracts."""

# ruff: noqa: F811

import base64
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from test_foundation import account, client, login, migrated  # noqa: F401

from app.discovery import process
from app.external_adapters import MCP
from app.geography import Geography, geographic_gate, search_plan
from app.integration_http import IntegrationError
from app.integration_schemas import IntegrationSettings

ROOT = "/api/v1"


def configure(test_client, headers, provider, settings, secret=None, application_id=None):
    response = test_client.post(
        ROOT + "/integrations",
        headers=headers,
        json={
            "provider": provider,
            "name": provider.title(),
            "authorized": True,
            "enabled": True,
            "settings": settings,
            "secret": secret,
            "application_id": application_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def run_provider(test_client, headers, provider_id, mail=False):
    path = (
        f"/integrations/gmail/{provider_id}/sync"
        if mail
        else f"/discovery/providers/{provider_id}/run"
    )
    queued = test_client.post(ROOT + path, headers=headers)
    assert queued.status_code == 202, queued.text
    execution = queued.json()["id"]
    process.run(execution)
    return test_client.get(f"{ROOT}/discovery/runs/{execution}").json()["report"]


def test_api_overlap_partial_jd_encrypted_credentials_and_quota(client, account, monkeypatch):
    headers = login(client, account()[0])
    monkeypatch.setattr("app.integration_api.publish", lambda _: True)
    adzuna = configure(
        client,
        headers,
        "adzuna",
        {"country": "DE", "daily_limit": 2, "page_size": 5},
        "test-Adzuna-key",
        "test-App-id",
    )
    jooble = configure(client, headers, "jooble", {"country": "DE"}, "test-Jooble-key")
    assert adzuna["has_credentials"]
    response = client.get(ROOT + "/integrations")
    assert all(
        value not in response.text
        for value in ("test-Adzuna-key", "test-App-id", "test-Jooble-key")
    )
    assert client.put(
        ROOT + "/preferences/locations",
        headers=headers,
        json={
            "targets": [
                {
                    "country": "DE",
                    "nationwide": False,
                    "cities": [{"name": "Berlin", "radius_km": 25}],
                }
            ],
        },
    ).is_success
    assert client.put(
        ROOT + "/preferences/jobs", headers=headers, json={"roles": ["analyst"]}
    ).is_success
    captured = []
    description = "This provider has an abbreviated description, which cannot establish complete job requirements."
    source_url = "https://www.linkedin.com/jobs/view/551100"

    def mock_request(url, method, headers, body, timeout, maximum, event_id=None):
        captured.append((url, method))
        if "api.adzuna.com" in url:
            parsed = urlsplit(url)
            params = parse_qs(parsed.query)
            assert params["app_key"] == ["test-Adzuna-key"]
            assert params["what"] == ["analyst"] and params["distance"] == ["25"]
            return json.dumps(
                {
                    "results": [
                        {
                            "id": 551100,
                            "title": "Finance analyst",
                            "company": {"display_name": "Example AG"},
                            "location": {"display_name": "Berlin"},
                            "redirect_url": source_url,
                            "description": description,
                        }
                    ]
                }
            ).encode(), {}
        assert url == "https://jooble.org/api/test-Jooble-key" and method == "POST"
        assert json.loads(body)["location"] == "Berlin"
        return json.dumps(
            {
                "jobs": [
                    {
                        "id": 630,
                        "title": "Finance analyst",
                        "company": "Example AG",
                        "location": "Berlin",
                        "link": source_url,
                        "snippet": description,
                    }
                ]
            }
        ).encode(), {}

    monkeypatch.setattr("app.integration_store.request", mock_request)
    report = run_provider(client, headers, adzuna["id"])
    assert report["status"] == "completed", report
    job = client.get(ROOT + "/jobs").json()["items"][0]
    detail = client.get(f"{ROOT}/jobs/{job['id']}").json()
    assert detail["description"]["metadata"]["status"] == "partial"
    assert detail["state"] == "details_pending"
    assert client.get(f"{ROOT}/jobs/{job['id']}/assessment").json()["state"] == "details_required"
    report = run_provider(client, headers, jooble["id"])
    assert report["metrics"]["consolidated"] == 1, report
    detail = client.get(f"{ROOT}/jobs/{job['id']}").json()
    assert {item["source"] for item in detail["sources"]} == {"adzuna", "jooble"}
    assert run_provider(client, headers, adzuna["id"])["metrics"]["reused_listings"] == 1
    limited = run_provider(client, headers, adzuna["id"])
    assert next(iter(limited["sources"].values()))["reason"] == "quota_exhausted"
    assert len(captured) == 3
    assert len(client.get(f"{ROOT}/integrations/{adzuna['id']}/usage").json()) == 2
    login(client, account()[0])
    assert client.get(f"{ROOT}/integrations/{adzuna['id']}").status_code == 404


def test_pending_description_does_not_replace_complete(client, account, monkeypatch):
    headers = login(client, account()[0])
    monkeypatch.setattr("app.integration_api.publish", lambda _: True)
    source_url = "https://www.linkedin.com/jobs/view/112245"
    saved = client.post(
        ROOT + "/jobs/import-url",
        headers=headers,
        json={
            "source_url": source_url,
            "title": "Developer",
            "employer": "Example AG",
            "description": "Build reporting systems and coordinate with engineering teams on reliability improvements.",
        },
    )
    assert saved.is_success, saved.text
    job = saved.json()["job_id"]
    item = configure(client, headers, "adzuna", {"country": "DE"}, "sample-secret", "sample-id")
    monkeypatch.setattr(
        "app.integration_store.request",
        lambda *_args, **_kwargs: (
            json.dumps(
                {
                    "results": [
                        {
                            "id": 22,
                            "title": "Developer",
                            "company": {"display_name": "Example AG"},
                            "redirect_url": source_url,
                            "description": "This dataset is only a snippet.",
                        }
                    ],
                }
            ).encode(),
            {},
        ),
    )
    report = run_provider(client, headers, item["id"])
    assert report["metrics"]["consolidated"] == 1, report
    assert client.get(f"{ROOT}/jobs/{job}").json()["description"]["metadata"]["complete"] is True


def test_mcp_correlated_streamable_http_and_allowlist():
    calls = []

    class Meter:
        def call(self, operation, url, method, headers, body, event_id=None):
            data = json.loads(body)
            calls.append((operation, data, dict(headers)))
            response = {
                "initialize": {"protocolVersion": "2025-03-26"},
                "notifications/initialized": {},
                "tools/list": {
                    "tools": [
                        {
                            "name": "jobs.search",
                            "inputSchema": {
                                "type": "object",
                                "required": ["query"],
                                "properties": {"query": {"type": "string"}},
                            },
                        }
                    ]
                },
                "tools/call": {"structuredContent": {"jobs": [{"title": "Engineer"}]}},
            }[data["method"]]
            return {"jsonrpc": "2.0", "id": event_id, "result": response}, {
                "Mcp-Session-Id": "fixture-session"
            }

    settings = IntegrationSettings(
        endpoint="https://mcp.example.com/api", search_tool="jobs.search"
    )
    mcp = MCP(Meter(), settings, {})
    mcp.connect()
    tools = mcp.tools()
    with pytest.raises(IntegrationError, match="authorized"):
        mcp.call("arbitrary", {}, tools)
    output = mcp.call("jobs.search", {"query": "engineer", "private": "do not send"}, tools)
    assert output["jobs"][0]["title"] == "Engineer"
    assert calls[-1][1]["params"]["arguments"] == {"query": "engineer"}
    assert calls[-1][2]["Mcp-Session-Id"] == "fixture-session"
    assert len(calls) == 4


def test_oauth_state_exact_account_and_idempotent_gmail_ingestion(client, account, monkeypatch):
    headers = login(client, account()[0])
    monkeypatch.setattr("app.integration_api.publish", lambda _: True)
    gmail = configure(
        client,
        headers,
        "gmail",
        {
            "client_id": "test-client.apps.googleusercontent.com",
            "mailbox_email": "candidate@example.com",
            "senders": ["jobs@linkedin.com"],
            "included_labels": ["Label_1"],
            "max_messages": 5,
        },
        "test-client-secret",
    )
    start = client.post(f"{ROOT}/integrations/gmail/{gmail['id']}/connect", headers=headers)
    assert start.is_success, start.text
    state = parse_qs(urlsplit(start.json()["url"]).query)
    assert state["code_challenge_method"] == ["S256"]
    assert state["scope"] == ["https://www.googleapis.com/auth/gmail.readonly"]
    assert state["redirect_uri"] == ["http://localhost:3000/api/v1/integrations/gmail/callback"]
    token_checks = []

    def authorize(fields):
        token_checks.append(fields["code_verifier"])
        return {
            "access_token": "fixture-access",
            "refresh_token": "fixture-refresh",
            "expires_at": "2099-01-01T00:00:00+00:00",
        }

    monkeypatch.setattr("app.gmail.oauth_token", authorize)
    monkeypatch.setattr(
        "app.gmail.request",
        lambda *_args, **_kwargs: (
            b'{"emailAddress":"candidate@example.com"}',
            {},
        ),
    )
    callback = ROOT + "/integrations/gmail/callback"
    query = {"state": state["state"][0], "code": "fixture-code"}
    bad = client.get(callback, params={**query, "state": "x" * 24}, follow_redirects=False)
    assert bad.headers["location"].endswith("gmail=error")
    # Restart after the failed callback clears the short-lived browser cookie.
    start = client.post(f"{ROOT}/integrations/gmail/{gmail['id']}/connect", headers=headers)
    query["state"] = parse_qs(urlsplit(start.json()["url"]).query)["state"][0]
    callback_response = client.get(callback, params=query, follow_redirects=False)
    assert callback_response.headers["location"].endswith("gmail=connected"), callback_response.text
    assert (
        client.get(callback, params=query, follow_redirects=False)
        .headers["location"]
        .endswith("gmail=error")
    )
    assert len(token_checks) == 1
    assert "fixture-refresh" not in client.get(ROOT + "/integrations/gmail").text
    content = " ".join(f"https://www.linkedin.com/jobs/view/{54200 + index}" for index in range(5))
    encoded = base64.urlsafe_b64encode(content.encode()).decode()
    requests = []

    def mailbox_fixture(url, method, hdr, body, timeout, maximum, event_id=None):
        resource = urlsplit(url).path.rsplit("/users/me/", 1)[1]
        params = parse_qs(urlsplit(url).query)
        requests.append((resource, params))
        assert hdr["Authorization"] == "Bearer fixture-access"
        if resource == "profile":
            response = {"historyId": "100", "emailAddress": "candidate@example.com"}
        elif resource == "messages":
            assert params["labelIds"] == ["Label_1"] and "jobs@linkedin.com" in params["q"][0]
            response = {"messages": [{"id": "messageA"}]}
        elif resource == "history":
            response = {
                "historyId": "101",
                "history": [{"messagesAdded": [{"message": {"id": "messageA"}}]}],
            }
        elif params.get("format") == ["metadata"]:
            response = {
                "labelIds": ["Label_1"],
                "sizeEstimate": 1000,
                "payload": {
                    "headers": [
                        {"name": "From", "value": "LinkedIn <jobs@linkedin.com>"},
                        {"name": "Subject", "value": "Your job alert"},
                    ],
                },
            }
        else:
            response = {"payload": {"mimeType": "text/plain", "body": {"data": encoded}}}
        return json.dumps(response).encode(), {}

    monkeypatch.setattr("app.integration_store.request", mailbox_fixture)
    assert run_provider(client, headers, gmail["id"], mail=True)["metrics"]["new_vacancies"] == 5
    later = run_provider(client, headers, gmail["id"], mail=True)
    assert later["status"] == "completed"
    assert next(iter(later["sources"].values()))["reused_messages"] == 1
    assert client.get(ROOT + "/jobs").json()["total"] == 5
    assert sum(resource == "messages/messageA" for resource, _ in requests) == 2


def test_location_plan_and_remote_country_eligibility():
    geography = Geography.model_validate(
        {
            "targets": [
                {
                    "country": "DE",
                    "nationwide": False,
                    "cities": [{"name": "Berlin", "radius_km": 25}],
                },
                {"country": "SG", "nationwide": True},
            ],
            "work_arrangements": ["remote"],
        }
    )
    queries = search_plan([{"keywords": "Analyst"}], geography, 10)
    assert [(item["country"], item["city"], item["radius_km"]) for item in queries] == [
        ("DE", "Berlin", 25),
        ("SG", None, 0),
    ]
    assert geographic_gate({"work_arrangement": "remote", "country": "DE"}, geography) == "review"
    assert (
        geographic_gate({"work_arrangement": "remote", "remote_scope": "worldwide"}, geography)
        == "pass"
    )
    assert (
        geographic_gate(
            {"work_arrangement": "remote", "remote_scope": "country", "country": "GB"}, geography
        )
        == "fail"
    )


def test_adzuna_pagination_reuses_four_and_creates_six(client, account, monkeypatch):
    headers = login(client, account()[0])
    monkeypatch.setattr("app.integration_api.publish", lambda _: True)
    source = configure(
        client,
        headers,
        "adzuna",
        {"country": "DE", "page_size": 5, "max_pages": 2},
        "fixture-key",
        "fixture-app",
    )

    def link(index):
        return f"https://www.linkedin.com/jobs/view/{83000 + index}"

    for index in range(4):
        response = client.post(
            ROOT + "/jobs/import-url",
            headers=headers,
            json={
                "source_url": link(index),
                "title": f"Analyst {index}",
                "employer": f"Company {index}",
            },
        )
        assert response.is_success, response.text

    pages = []

    def fixture(url, method, headers, body, timeout, maximum, event_id=None):
        page = int(urlsplit(url).path.rsplit("/", 1)[1])
        pages.append(page)
        return json.dumps(
            {
                "results": [
                    {
                        "id": index + 1,
                        "title": f"Analyst {index}",
                        "company": {"display_name": f"Company {index}"},
                        "redirect_url": link(index),
                        "description": "A provider summary requiring additional evidence.",
                    }
                    for index in range((page - 1) * 5, page * 5)
                ]
            }
        ).encode(), {}

    monkeypatch.setattr("app.integration_store.request", fixture)
    report = run_provider(client, headers, source["id"])
    assert report["status"] == "completed", report
    assert pages == [1, 2]
    assert report["metrics"]["new_vacancies"] == 6 and report["metrics"]["consolidated"] == 4
    assert report["metrics"]["pending_assessment"] == 0
    assert client.get(ROOT + "/jobs").json()["total"] == 10
    coverage = client.get(ROOT + "/discovery/provider-statistics").json()
    assert coverage[0]["unique_vacancies"] == 10 and coverage[0]["requests"] == 2
