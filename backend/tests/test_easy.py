"""UX-05. Only synthetic provider responses and isolated candidate accounts."""

# ruff: noqa: F811
import base64
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
import sqlalchemy as sa
from test_assessment import OPTIONAL, ROOT, SKILL, provider_fixture
from test_documents import BLOCKS
from test_foundation import account, client, login, migrated  # noqa: F401
from test_platform import actors  # noqa: F401

from app import (
    ai_provider,
    assessment_worker,
    candidate_jobs,
    discovery,
    document_worker,
    operations,
)
from app.candidate_jobs import plan
from app.cv_text import DOCX
from app.db import config, engine, now
from app.document_render import TEMPLATES, render_docx
from app.integration_models import mailboxes
from app.models import ai_usage, credentials, profiles
from app.vault import cipher

E = ROOT + "/easy"
LUNA = "gpt-6-luna"
OTHER = "gpt-4.1-mini"
KEY = "synthetic-personal-credential"
USAGE = {"prompt_tokens": 12, "completion_tokens": 9, "total_tokens": 21}


@pytest.fixture
def provider(monkeypatch):
    def answer(url, key, path, timeout=15, payload=None):
        assert url == "https://api.openai.com/v1"
        if key == "invalid":
            raise ai_provider.AccessError("Rejected")
        if path == "/models":
            return {
                "data": [
                    {"id": s}
                    for s in ([OTHER] if key == "alternate" else [OTHER, LUNA, "arbitrary"])
                ]
            }
        assert path == "/chat/completions" and payload["response_format"]["type"] == "json_object"
        assert "max_completion_tokens" in payload and "temperature" not in payload
        if key == "quota":
            raise ai_provider.AccessError("Check billing and available quota")
        return {"choices": [{"message": {"content": '{"ok":true}'}}], "usage": USAGE}

    monkeypatch.setattr(ai_provider, "provider_request", answer)


def connect(c, h, key=KEY, model=LUNA):
    result = c.post(
        E + "/openai", headers=h, json={"api_key": key, "model": model, "approve_test": True}
    )
    assert result.is_success and result.json().get("connected"), result.text
    assert key not in result.text + c.get(E).text + c.get(ROOT + "/credentials").text


def test_key_lifecycle_and_isolation(actors, provider, monkeypatch):
    (admin, ah), (first, h, a), (second, j, b) = actors
    assert first.get(E).json()["default_easy"]
    assert admin.put(
        ROOT + "/integrations/ai/provider",
        headers=ah,
        json={"enabled": True, "api_key": "shared-key", "default_model": OTHER},
    ).is_success
    assert admin.post(ROOT + "/integrations/ai/provider/test", headers=ah).is_success
    assert first.post(E + "/models", headers=h, json={"api_key": "invalid"}).status_code == 422
    options = first.post(E + "/models", headers=h, json={"api_key": KEY}).json()
    assert options["recommended"] == LUNA and set(options["models"]) == {LUNA, OTHER}
    assert (
        first.post(E + "/models", headers=h, json={"api_key": "alternate"}).json()["recommended"]
        is None
    )
    assert (
        first.post(
            E + "/openai",
            headers=h,
            json={"api_key": "alternate", "model": LUNA, "approve_test": True},
        ).status_code
        == 409
    )
    connect(first, h)
    assert second.post(E + "/models", headers=j, json={}).status_code == 422
    assert second.get(E).json()["source"] == "platform"
    assert first.post(E + "/save", headers=h, json={"consent": True}).is_success
    assert first.post(E + "/start", headers=h, json={}).status_code == 409
    assert first.get(E).json()["missing"]
    assert second.post(E + "/save", headers=j, json={"consent": True}).is_success

    def owner(db, identity):
        return db.scalar(
            sa.select(profiles.c.id).where(profiles.c.owner_user_id == UUID(identity["id"]))
        )

    with engine.begin() as db:
        target = owner(db, a)
        blob = ai_provider.stored_key(db, None, target)
        assert KEY not in str(blob) and cipher.decrypt(blob) == KEY
        assert cipher.decrypt(ai_provider.stored_key(db, None, owner(db, b))) == "shared-key"
        for task in (
            "cv-parsing",
            "preference-interpretation",
            "professional-assessment",
            "language-requirements",
            "cv-personalization",
            "email",
            "browser",
        ):
            assert plan(db, target, task)["model"] == LUNA
        usage = (
            db.execute(sa.select(ai_usage).where(ai_usage.c.candidate_id == target))
            .mappings()
            .one()
        )
        assert usage.usage == USAGE and usage.provider == "personal-openai"
    failure = first.post(
        E + "/openai", headers=h, json={"api_key": "quota", "model": OTHER, "approve_test": True}
    )
    assert "billing" in failure.json()["error"]
    assert first.get(E).json()["model"].startswith("GPT-6 Luna")
    connect(first, h, "alternate", OTHER)
    with engine.begin() as db:
        assert cipher.decrypt(ai_provider.stored_key(db, None, target)) == "alternate"
        current = plan(db, target, "browser")
        run = db.execute(
            sa.select(ai_usage.c.execution_id.label("id")).where(ai_usage.c.candidate_id == target)
        ).first()

        def denied(*args):
            raise ai_provider.AccessError("Key revoked")

        monkeypatch.setattr(candidate_jobs, "provider_request", denied)
        with pytest.raises(ai_provider.AccessError):
            candidate_jobs.infer(db, target, run, "browser", current, "alternate", [])
        with pytest.raises(ai_provider.ProviderError):
            plan(db, target, "browser")
    assert "Key revoked" in first.get(ROOT + "/agent/action-required").text
    assert first.post(E + "/source/disabled", headers=h).is_success
    with engine.begin() as db:
        assert ai_provider.stored_key(db, None, target) is None
        assert not db.scalar(
            sa.select(credentials.c.id).where(
                credentials.c.owner_user_id == UUID(a["id"]),
                credentials.c.provider == "personal-openai",
            )
        )
    assert first.post(E + "/source/platform", headers=h).is_success
    assert first.get(E).json()["connected"]
    assert admin.put(
        ROOT + "/preferences/ai-budgets", headers=ah, json={"global_daily_requests": 0}
    ).is_success
    assert (
        first.post(
            E + "/openai", headers=h, json={"api_key": KEY, "model": LUNA, "approve_test": True}
        ).status_code
        == 422
    )


def test_preserve_advanced(client, account):
    h = login(client, account()[0])

    def put(path, body):
        assert client.put(ROOT + path, json=body, headers=h).is_success

    put("/preferences/professional-threshold", {"minimum": 91})
    put("/preferences/documents", {"cv_level": "disabled", "ai_consent": False})
    put("/agent/settings", {"mode": "assessment", "assessment_limit": 2})
    before = client.get(ROOT + "/agent").json()["policy"]
    assert client.post(E + "/save", headers=h, json={"consent": True}).is_success
    assert before == client.get(ROOT + "/agent").json()["policy"]
    assert client.get(ROOT + "/preferences/professional-threshold").json()["minimum"] == 91
    assert client.get(ROOT + "/preferences/documents").json()["ai_consent"] is False


@pytest.mark.parametrize("uat", [False, True, "search"])
def test_mail_to_prepared_after_logout(actors, monkeypatch, provider, uat):
    (admin, ah), (c, h, a), (other, oh, _) = actors
    monkeypatch.setattr(config, "scheduler_enabled", True)
    connect(c, h)
    assert c.post(E + "/save", headers=h, json={"consent": True}).is_success
    assert c.get(ROOT + "/preferences/professional-threshold").json()["minimum"] == 75
    assert admin.put(
        ROOT + "/platform/providers/gmail",
        headers=ah,
        json={
            "provider": "gmail",
            "name": "Google",
            "enabled": True,
            "authorized": True,
            "settings": {"client_id": "test-app"},
            "secret": "test-google",
        },
    ).is_success
    email = a["email"]
    monkeypatch.setattr(
        "app.gmail.oauth_token",
        lambda fields: {
            "access_token": "test",
            "refresh_token": "test-refresh",
            "expires_at": "2099-01-01T00:00:00+00:00",
        },
    )

    def oauth(address):
        started = c.post(E + "/gmail", headers=h, json={"email": email})
        assert started.is_success, started.text
        query = parse_qs(urlsplit(started.json()["url"]).query)
        assert query["scope"] == ["https://www.googleapis.com/auth/gmail.readonly"]
        monkeypatch.setattr(
            "app.gmail.request",
            lambda *args, **kwargs: (json.dumps({"emailAddress": address}).encode(), {}),
        )
        return c.get(
            ROOT + "/integrations/gmail/callback",
            params={"state": query["state"][0], "code": "test"},
            follow_redirects=False,
        ).headers["location"]

    assert oauth("wrong@example.org").endswith("gmail=error")
    assert oauth(email).endswith("settings?mode=easy&gmail=connected")
    box = c.get(E).json()["mail"]
    assert box["connected"] and box["monitor"] and not box["recruitment"]
    assert (
        other.post(
            ROOT + "/integrations/gmail/" + box["id"] + "/disconnect", headers=oh
        ).status_code
        == 404
    )
    assert c.post(E + "/start", headers=h, json={}).status_code == 409
    suggestions = [
        (
            "personal",
            {"full_name": "Léonie Müller", "email": "leonie@example.com"},
            "Léonie Müller leonie@example.com",
        ),
        (
            "employment",
            {"company": "Example AG", "title": "Analyst", "start": "Oct, 2026", "end": "Current"},
            "Analyst Example AG Oct, 2026 - Current",
        ),
        (
            "employment",
            {"company": "Firma GmbH", "title": "Buchhalter", "start": "2015", "end": "März 2024"},
            "Buchhalter Firma GmbH 2015 - März 2024",
        ),
        (
            "education",
            {"institution": "Universität Zürich", "qualification": "BSc"},
            "BSc Universität Zürich",
        ),
        ("skills", {"name": "Monthly financial reporting"}, "Monthly financial reporting"),
        ("languages", {"name": "German", "code": "de", "level": "A1"}, "German A1"),
    ]
    blocks = [("body", v) for _, _, v in suggestions] if uat else BLOCKS
    upload = c.post(
        ROOT + "/profile/cv",
        headers=h,
        files={"file": ("cv.docx", render_docx(blocks, TEMPLATES["classic"], "de"), DOCX)},
    )
    assert upload.is_success
    if uat:
        monkeypatch.setattr(candidate_jobs, "publish", lambda _: True)

        def extract(url, key, path, timeout, payload):
            assert key == KEY and payload["model"] == LUNA
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "facts": [
                                        {"section": k, "value": v, "evidence": e}
                                        for k, v, e in suggestions
                                    ]
                                }
                            )
                        }
                    }
                ],
                "usage": USAGE,
            }

        monkeypatch.setattr(candidate_jobs, "provider_request", extract)
        for step in ("extract", "parse"):
            task = c.post(
                ROOT + "/profile/cv/" + upload.json()["id"] + "/" + step,
                headers=h,
                json={"consent": True},
            )
            assert task.is_success, task.text
            candidate_jobs.process.run(task.json()["id"])
        review = ROOT + "/profile/cv-review"
        entries = c.get(review).json()
        assert len(entries) == 6, (entries, c.get(ROOT + "/profile/setup/processing").text)
        assert not other.get(review).json()
        assert c.post(review, headers=h, json=[e["id"] for e in entries]).status_code == 409
        for entry in entries:
            if entry["bulk"]:
                skill = entry["id"]
                assert c.post(review, headers=h, json=[skill]).is_success
            else:
                assert c.put(
                    ROOT + "/profile/knowledge/" + entry["section"] + "/" + entry["id"],
                    headers=h,
                    json={},
                ).is_success
        assert not c.get(review).json()
    else:

        def fact(kind, value):
            return c.post(
                ROOT + "/profile/knowledge/" + kind, headers=h, json={"value": value}
            ).json()["id"]

        fact("personal", {"full_name": "Léonie Müller", "email": "leonie@example.com"})
        skill = fact("skills", {"name": "Monthly financial reporting"})
        fact("languages", {"name": "German", "code": "de", "level": "A1"})
    assert c.put(ROOT + "/preferences/jobs", headers=h, json={"roles": ["Finance"]}).is_success
    provider_fixture(monkeypatch, skill, OPTIONAL, extended=uat)
    respond = candidate_jobs.provider_request

    def model(url, key, path, timeout, payload):
        assert key == KEY and payload["model"] == LUNA
        context = json.loads(payload["messages"][1]["content"])
        if "kind" in context:
            return {
                "choices": [
                    {"message": {"content": json.dumps({"claims": context["evidence"][:1]})}}
                ],
                "usage": USAGE,
            }
        return respond(url, "fixture-key", path, timeout, payload)

    monkeypatch.setattr(candidate_jobs, "provider_request", model)
    link = "https://boards.greenhouse.io/agent-fixture/jobs/42"

    alert = (
        "Title: Finance Analyst\nEmployer: Controlled AG\nLocation: Berlin\nhttps://linkedin.com/jobs/view/123 https://linkedin.com/jobs/view/123\n\nTitle: Controller\nEmployer: Other AG\nhttps://linkedin.com/jobs/view/456"
        if uat
        else link + " " + link
    )

    def google(url, *args, **kwargs):
        u = urlsplit(url)
        if u.path.endswith("profile"):
            result = {"historyId": "100", "emailAddress": email}
        elif u.path.endswith("messages"):
            result = {"messages": [{"id": "jobA"}]}
        elif "metadata" in parse_qs(u.query).get("format", []):
            result = {
                "labelIds": ["INBOX"],
                "payload": {"headers": [{"name": "From", "value": "jobs@greenhouse.io"}]},
            }
        else:
            result = {
                "payload": {
                    "mimeType": "text/plain",
                    "body": {"data": base64.urlsafe_b64encode(alert.encode()).decode()},
                }
            }
        return json.dumps(result).encode(), {}

    monkeypatch.setattr("app.integration_store.request", google)
    deliveries = []
    for module in (discovery, assessment_worker, document_worker):
        monkeypatch.setattr(
            module,
            "publish",
            lambda identifier, m=module: deliveries.append((m.process, identifier)) or True,
        )
    instant = now()
    monkeypatch.setattr("app.agent_service.now", lambda: instant)

    def tick():
        nonlocal instant
        operations.dispatch.run()
        pending, deliveries[:] = deliveries.copy(), []
        for task, identifier in pending:
            task.run(str(identifier))
        instant += timedelta(seconds=31)

    if uat == "search":
        from test_ux701 import enable

        enable(admin, ah, c, h, monkeypatch)
    start = c.post(E + "/start", headers=h, json={})
    assert start.is_success, (start.text, c.get(E).text, c.get(ROOT + "/agent").text)
    assert c.post(ROOT + "/auth/logout", headers=h).is_success
    tick()
    from test_foundation import NEW_PASSWORD

    h = login(c, email, NEW_PASSWORD)
    assert c.get(ROOT + "/jobs").json()["total"] == (2 if uat else 1), c.get(ROOT + "/agent").text
    assert "details_pending" in c.get(ROOT + "/agent/action-required").text
    assert oauth(email).endswith("gmail=connected")
    with engine.connect() as db:
        assert (
            db.scalar(
                sa.select(mailboxes.c.checkpoint).where(
                    mailboxes.c.integration_id == UUID(box["id"])
                )
            )["cursor"]
            == "100"
        )
    if uat == "search":
        from test_ux701 import DESCRIPTION

        monkeypatch.setattr(
            "app.job_adapters.feed_json",
            lambda *args: {
                "title": "Finance Analyst",
                "id": 42,
                "location": {"name": "Berlin"},
                "absolute_url": link,
                "content": SKILL + " " + OPTIONAL + " Cover letter optional. " + DESCRIPTION,
            },
        )
    else:
        assert c.put(
            ROOT + "/discovery/configuration/job-sources",
            headers=h,
            json={
                "boards": [
                    {
                        "adapter": "greenhouse",
                        "account": "agent-fixture",
                        "employer": "Controlled AG",
                        "authorized": True,
                        "enabled": True,
                    }
                ]
            },
        ).is_success
        monkeypatch.setattr(
            "app.job_adapters.feed_json",
            lambda *args: {
                "jobs": [
                    {
                        "title": "Finance Analyst",
                        "id": 42,
                        "location": {"name": "Berlin"},
                        "absolute_url": link,
                        "content": SKILL + " " + OPTIONAL + " Cover letter optional.",
                    }
                ]
            },
        )
    if not uat:
        instant += timedelta(hours=5)
    assert c.post(ROOT + "/auth/logout", headers=h).is_success
    for _ in range(5):
        tick()
    h = login(c, email, NEW_PASSWORD)
    assert c.get(ROOT + "/jobs").json()["total"] == (2 if uat else 1)
    if uat:
        pending = c.get(ROOT + "/agent/action-required").text
        assert "No permitted source" in pending and "Other AG" in pending
        jobs = c.get(ROOT + "/jobs").json()["items"]
        supported = next(j for j in jobs if j["details"]["employer"] == "Controlled AG")
        if uat == "search":
            detail = c.get(ROOT + "/jobs/" + supported["id"]).json()
            assert len(detail["sources"]) == 2 and detail["details"]["source"] == "linkedin", (
                detail["enrichment"]
            )
            assert c.get(ROOT + "/vacancy-search").json()["requests"] == 2
        assert supported["assessment_summary"]["score"] == 95
        assert supported["assessment_summary"]["state"] == "qualified"
    packages = c.get(ROOT + "/application-packages").json()
    assert len(packages) == 1, (
        c.get(ROOT + "/agent").text,
        c.get(ROOT + "/agent/action-required").text,
    )
    package = packages[0]
    assert package["status"] == "awaiting_approval", package
    assert set(package["documents"]) == {"cv", "letter"}
    for doc in package["documents"].values():
        assert c.post(
            ROOT + "/documents/versions/" + doc["id"] + "/approve", headers=h, json={}
        ).is_success
    tick()
    entries = c.get(ROOT + "/application-executions").json()
    assert len(entries) == 1 and entries[0]["state"] in {"prepared", "manual_handoff"}, entries
    assert c.post(ROOT + "/agent/control/pause", headers=h).json()["state"] == "paused"


def test_recheck_revocation_and_daily_cap(client, account, monkeypatch, provider):
    from app.candidate_jobs import BudgetError, budget_cost
    from app.candidate_schemas import Budget
    from app.models import runs

    email, user, _ = account(platform=False)
    h = login(client, email)
    connect(client, h)
    assert client.post(E + "/save", headers=h, json={"consent": True}).is_success
    assert client.get(E + "/mailbox").json() == {"available": False, "connected": False}
    with engine.begin() as db:
        owner = db.scalar(sa.select(profiles.c.id).where(profiles.c.owner_user_id == user))
        run = db.scalar(sa.select(runs.c.id).where(runs.c.user_id == user))
        budget = Budget().model_dump()
        db.execute(
            ai_usage.insert(),
            [
                {
                    "candidate_id": owner,
                    "execution_id": run,
                    "task": "browser",
                    "provider": "personal-openai",
                    "model": LUNA,
                    "usage": USAGE,
                    "duration_ms": 5,
                    "success": True,
                }
                for _ in range(29)
            ],
        )
        with pytest.raises(BudgetError, match="daily AI request"):
            budget_cost(db, owner, budget, LUNA, 1, 1)

    def denied(*args):
        raise ai_provider.AccessError("Recheck access")

    monkeypatch.setattr(ai_provider, "provider_request", denied)
    assert client.post(E + "/models", headers=h, json={}).json()["error"] == "Recheck access"
    assert not client.get(E).json()["connected"]
    assert "ai_access" in client.get(ROOT + "/agent/action-required").text


def test_recruitment_consent_filters_and_gmail_expiry(actors, monkeypatch):
    from app.integration_models import integrations
    from app.integration_schemas import IntegrationSettings
    from app.recruitment_mail import selected

    (admin, ah), (c, h, a), _ = actors
    assert admin.put(
        ROOT + "/platform/providers/gmail",
        headers=ah,
        json={
            "provider": "gmail",
            "name": "Google",
            "enabled": True,
            "authorized": True,
            "settings": {"client_id": "test-app"},
            "secret": "test-google",
        },
    ).is_success
    assert c.post(
        E + "/gmail", headers=h, json={"email": a["email"], "recruitment": True}
    ).is_success
    row = c.get(ROOT + "/integrations").json()["items"][0]
    settings = IntegrationSettings.model_validate(row["settings"])
    assert (
        settings.recruitment_monitor
        and settings.recruitment_interval_minutes == 30
        and not settings.recruitment_ai
    )
    filters = settings.model_copy(
        update={
            "included_labels": settings.recruitment_labels,
            "subject_keywords": settings.recruitment_subjects,
        }
    )

    def mail(title):
        return {
            "labelIds": ["INBOX"],
            "payload": {"headers": [{"name": "Subject", "value": title}]},
        }

    assert selected(mail("Interview invitation"), filters)
    assert not selected(mail("Family photos"), filters)
    with engine.begin() as db:
        db.execute(
            integrations.update()
            .where(integrations.c.id == UUID(row["id"]))
            .values(health={"status": "authentication_expired"})
        )
    item = next(i for i in c.get(ROOT + "/agent/action-required").json() if i["id"] == row["id"])
    assert item["lane"] == "attention" and item["href"] == "/settings?mode=easy"
