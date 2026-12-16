"""Phase 02 workflow checks against migrated disposable services."""

import io
import json
from zipfile import ZipFile

import pytest
from test_foundation import account, client, login, migrated  # noqa: F401

from app.ai_provider import ProviderError, endpoint, public_addresses
from app.candidate import language_gate
from app.candidate_jobs import process
from app.candidate_schemas import LanguagePolicy
from app.cv_text import DOCX

ROOT = "/api/v1"


def docx():
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:tbl><w:tr><w:tc><w:p><w:r><w:t>"
            "Softwareentwicklung bei Universität"
            "</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>",
        )
    return buffer.getvalue()


def test_candidate_settings_and_independent_versions(client, account):  # noqa: F811
    headers = login(client, account()[0])
    path = f"{ROOT}/profile/knowledge"
    response = client.post(f"{path}/skills", headers=headers, json={"value": {"name": "Python"}})
    assert response.status_code == 201, response.text
    fact = response.json()["id"]
    for domain, value in (
        ("professional-threshold", {"minimum": 0}),
        ("languages", None),
        ("documents", {"cv_level": "moderate"}),
        ("automation", {"frequency_minutes": 120}),
        ("instructions", {"text": "Prefer flexible roles."}),
    ):
        if domain == "languages":
            response = client.post(
                f"{path}/{domain}",
                headers=headers,
                json={
                    "value": {"name": "German", "code": "de", "level": "A1"},
                },
            )
        else:
            response = client.put(f"{ROOT}/preferences/{domain}", headers=headers, json=value)
        assert response.is_success, response.text
    response = client.put(
        f"{ROOT}/preferences/professional-scoring", headers=headers, json={"language": 5}
    )
    assert response.status_code == 422
    response = client.get(f"{ROOT}/preferences/versions").json()
    assert [row["version"] for row in response if row["domain"] == "professional-profile"] == [1]
    response = client.put(f"{path}/skills/{fact}", headers=headers, json={"value": {"name": "SQL"}})
    assert response.json()["status"] == "corrected"
    response = client.get(f"{ROOT}/preferences/versions").json()
    assert sorted(
        row["version"] for row in response if row["domain"] == "professional-profile"
    ) == [1, 2]
    # Profile completeness is based on actual persisted facts and policy.
    readiness = client.get(f"{ROOT}/profile/completeness").json()
    assert readiness["threshold"] == 0
    assert readiness["verified_count"] == 2
    assert not readiness["ready_for_assessment"]


@pytest.mark.parametrize(
    ("level", "required", "mandatory", "expected"),
    [
        ("A1", "B2", True, "fail"),
        ("A1", "fluent", True, "fail"),
        ("A1", "B2", False, "pass"),
        ("C1", "B2", True, "pass"),
        ("C1", "unknown", True, "review"),
        (None, "B2", True, "review"),
    ],
)
def test_language_gate(level, required, mandatory, expected):
    assert language_gate(level, required, mandatory, LanguagePolicy()) == expected


def test_private_provider_destinations(monkeypatch):
    for url in (
        "http://example.org",
        "https://a:b@example.org",
        "https://example.org:8080",
        "https://example.org/v1?query",
        "https://example.org/v1/../admin",
    ):
        with pytest.raises(ProviderError):
            endpoint(url)

    def mixed_dns(*args, **kwargs):
        return [
            (None, None, None, None, (address, 443)) for address in ("1.1.1.1", "169.254.169.254")
        ]

    monkeypatch.setattr("app.ai_provider.socket.getaddrinfo", mixed_dns)
    with pytest.raises(ProviderError):
        public_addresses("example.org")


def test_cv_provider_and_review(client, account, monkeypatch):  # noqa: F811
    headers = login(client, account()[0])
    monkeypatch.setattr("app.candidate_jobs.publish", lambda _: True)
    provider = f"{ROOT}/integrations/ai/provider"
    response = client.put(
        provider,
        headers=headers,
        json={
            "enabled": True,
            "api_key": "test-key-not-returned",
            "default_model": "test-model",
        },
    )
    assert response.status_code == 200, response.text
    assert "test-key-not-returned" not in response.text
    assert response.json()["masked"]
    monkeypatch.setattr(
        "app.ai_provider.provider_request", lambda *_: {"data": [{"id": "test-model"}]}
    )
    assert client.post(f"{provider}/test", headers=headers).json()["status"] == "connected"
    path = f"{ROOT}/profile/cv"
    original = docx()
    response = client.post(path, headers=headers, files={"file": ("profile.docx", original, DOCX)})
    assert response.status_code == 201, response.text
    version = response.json()["id"]
    assert client.get(f"{path}/versions").json()[0]["active"]
    run = client.post(f"{path}/{version}/extract", headers=headers).json()
    process.run(run["id"])
    assert client.get(f"{ROOT}/executions/{run['id']}").json()["status"] == "succeeded"
    assert (
        client.post(
            f"{path}/{version}/parse",
            headers=headers,
            json={"consent": False},
        ).status_code
        == 422
    )

    def fake_completion(url, key, route, timeout, payload):
        assert key == "test-key-not-returned"
        assert route == "/chat/completions"
        assert "Softwareentwicklung bei Universität" in payload["messages"][1]["content"]
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "facts": [
                                    {
                                        "section": "skills",
                                        "value": {"name": "Softwareentwicklung"},
                                        "evidence": "Softwareentwicklung bei Universität",
                                    }
                                ]
                            }
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 10, "total_tokens": 22},
        }

    monkeypatch.setattr("app.candidate_jobs.provider_request", fake_completion)
    parse = f"{path}/{version}/parse"
    response = client.post(parse, headers=headers, json={"consent": True})
    assert response.status_code == 202, response.text
    run = response.json()
    process.run(run["id"])
    result = client.get(f"{ROOT}/executions/{run['id']}").json()
    assert result["status"] == "succeeded", result
    assert result["result"]["suggestions"] == 1
    assert client.post(parse, headers=headers, json={"consent": True}).json()["id"] == run["id"]
    usage = client.get(f"{ROOT}/integrations/ai/usage").json()
    assert usage[0]["usage"]["total_tokens"] == 22
    assert usage[0]["estimated_cost"] is None
    knowledge = f"{ROOT}/profile/knowledge/skills"
    fact = client.get(knowledge).json()[0]
    assert fact["status"] == "pending"
    assert (
        client.put(f"{knowledge}/{fact['id']}", headers=headers, json={}).json()["status"]
        == "verified"
    )

    # A second interpretation of the same evidence cannot replace an approved skill.
    duplicate = client.post(parse, headers=headers, json={"consent": True, "force": True}).json()
    process.run(duplicate["id"])
    setup = client.get(f"{ROOT}/profile/setup").json()
    assert setup["groups"]["skills"]["pending"] == 1
    assert len(setup["groups"]["skills"]["verified"]) == 1
    assert "work-authorization" not in setup["groups"]
    suggestion = next(row for row in client.get(knowledge).json() if row["status"] == "pending")
    assert (
        client.put(
            f"{knowledge}/{suggestion['id']}", headers=headers, json={"reject": True}
        ).json()["status"]
        == "rejected"
    )
    reviewed = client.get(f"{ROOT}/profile/setup").json()["groups"]["skills"]
    assert reviewed == {"pending": 0, "verified": [fact["value"]]}
    client.put(f"{ROOT}/preferences/ai-budgets", headers=headers, json={"token_limit": 1})
    retry = client.post(parse, headers=headers, json={"consent": True, "force": True}).json()
    process.run(retry["id"])
    assert "token bound" in client.get(f"{ROOT}/executions/{retry['id']}").json()["error_summary"]
    assert len(client.get(f"{ROOT}/integrations/ai/usage").json()) == 2

    owner_file = client.get(f"{path}/versions").json()[0]["file_id"]
    assert client.get(f"{ROOT}/files/{owner_file}").content == original
    login(client, account()[0])
    assert client.get(f"{ROOT}/files/{owner_file}").status_code == 404
    assert client.get(knowledge).json() == []
    assert client.get(f"{path}/versions").json() == []


def test_preference_proposal_requires_confirmation(client, account, monkeypatch):  # noqa: F811
    headers = login(client, account()[0])
    monkeypatch.setattr("app.candidate_jobs.publish", lambda _: True)
    assert client.put(
        f"{ROOT}/integrations/ai/provider",
        headers=headers,
        json={
            "enabled": True,
            "api_key": "test-key",
            "default_model": "test-model",
        },
    ).is_success
    assert client.put(
        f"{ROOT}/preferences/jobs",
        headers=headers,
        json={
            "roles": ["Operations manager"],
        },
    ).is_success
    assert client.put(
        f"{ROOT}/preferences/instructions",
        headers=headers,
        json={
            "text": "Maybe consider analyst roles. Flexible conditions are important.",
        },
    ).is_success

    def fake_completion(url, key, route, timeout, payload):
        context = json.loads(payload["messages"][1]["content"])
        assert context["confirmed_preferences"]["roles"] == ["Operations manager"]
        assert set(context) == {"confirmed_preferences", "task_input"}
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "preferences": {"roles": ["Analyst"]},
                                "professional_threshold": 83,
                                "daily_document_limit": 5,
                                "ambiguities": ["What does flexible mean?"],
                            }
                        )
                    }
                }
            ]
        }

    monkeypatch.setattr("app.candidate_jobs.provider_request", fake_completion)
    queued = client.post(f"{ROOT}/preferences/interpret", headers=headers, json={"consent": True})
    assert queued.status_code == 202
    run = queued.json()["id"]
    process.run(run)
    execution = client.get(f"{ROOT}/executions/{run}").json()
    assert execution["status"] == "succeeded", execution
    assert execution["result"]["changed_confirmed_fields"] == ["roles"]
    assert execution["result"]["professional_threshold"] == 83
    assert execution["result"]["daily_document_limit"] == 5
    assert client.get(f"{ROOT}/profile/setup").json()["minimum"] is None
    assert execution["result"]["ambiguities"] == ["What does flexible mean?"]
    assert client.get(f"{ROOT}/preferences/jobs").json()["roles"] == ["Operations manager"]
    draft = {"consent": False, "draft": "Explore hybrid work."}
    assert (
        client.post(f"{ROOT}/preferences/interpret", headers=headers, json=draft).status_code == 422
    )
    draft["consent"] = True
    second = client.post(f"{ROOT}/preferences/interpret", headers=headers, json=draft).json()["id"]
    assert second != run
    process.run(second)
    assert client.get(f"{ROOT}/executions/{second}").json()["status"] == "succeeded"
    assert client.get(f"{ROOT}/preferences/instructions").json()["text"].startswith("Maybe")
    assert client.get(f"{ROOT}/preferences/jobs").json()["roles"] == ["Operations manager"]


def test_threshold_and_hard_filters():
    from app.candidate import hard_filter_gate, language_interpretation, threshold_gate
    from app.candidate_schemas import Jobs

    assert threshold_gate(75, 75) == "pass"
    assert threshold_gate(74, 75) == "fail"
    assert threshold_gate(100, None) == "review"
    preferences = Jobs.model_validate(
        {
            "rules": [
                {"field": "location", "value": "Berlin", "policy": "preferred"},
                {"field": "employment", "value": "Permanent", "policy": "mandatory"},
                {"field": "employment", "value": "Temporary", "policy": "excluded"},
            ]
        }
    )
    assert hard_filter_gate({"employment": {"permanent"}}, preferences) == "pass"
    assert hard_filter_gate({}, preferences) == "review"
    assert hard_filter_gate({"employment": {"temporary"}}, preferences) == "fail"
    result = language_interpretation("Gute Deutschkenntnisse", LanguagePolicy())
    assert result["level"] == "unknown" and result["uncertain"]
