"""UX-04 uses the real candidate, package, decision and notification APIs."""

# ruff: noqa: F811
from datetime import timedelta
from uuid import UUID

import sqlalchemy as sa
from test_applications import FIXTURE, ROOT, prepare_application, ready_package
from test_foundation import account, client, login, migrated  # noqa: F401
from test_recruitment import pair_bot

from app import application_screening as screening
from app.application_models import applications
from app.db import config, engine, now
from app.recruitment_models import events, notifications
from app.telegram_delivery import collect_application_events


def inbox(client):
    response = client.get(ROOT + "/agent/action-required")
    assert response.is_success, response.text
    return response.json()


def act(client, h, item, action, **kw):
    return client.post(
        ROOT + "/decisions/items/" + item["key"],
        json={"revision": item["revision"], "action": action, **kw},
        headers=h,
    )


def test_reuse(client, account, monkeypatch):
    monkeypatch.setattr(config, "application_fixture_enabled", True)
    h, j, p, _ = ready_package(client, account, monkeypatch, FIXTURE)
    row = prepare_application(client, h, j, p, FIXTURE, method="fixture_playwright")
    item = next(i for i in inbox(client) if i["id"] == row["id"])
    assert item["question"] == screening.QUESTION
    assert act(client, h, item, "answer", answer="yes").status_code == 422
    assert act(client, h, item, "answer", answer=False, reuse=True).is_success
    assert act(client, h, item, "answer", answer=True).status_code == 409
    url = ROOT + "/decisions/availability"
    saved = client.get(url).json()
    assert saved["active"] and saved["answer"] is False
    with engine.begin() as db:
        owner = db.scalar(
            sa.select(applications.c.candidate_id).where(applications.c.id == UUID(row["id"]))
        )
        assert screening.fixture_screening(db, owner, None, "Other")["screening"]["answer"] is None
        assert (
            screening.fixture_screening(db, owner, None, "Example AG")["screening"]["answer"][
                "value"
            ]
            is False
        )
    changed = client.put(
        url, json={"revision": saved["revision"], "answer": True}, headers=h
    ).json()
    assert changed["answer"] and changed["revision"] > saved["revision"]
    assert (
        client.put(url, json={"revision": saved["revision"], "answer": None}, headers=h).status_code
        == 409
    )
    monkeypatch.setattr(screening, "now", lambda: now() + timedelta(days=31))
    assert not client.get(url).json()["active"]
    with engine.begin() as db:
        assert (
            screening.fixture_screening(db, owner, None, "Example AG")["screening"]["answer"]
            is None
        )
    assert client.put(
        url, json={"revision": changed["revision"], "answer": None}, headers=h
    ).is_success
    assert not client.get(url).json()
    assert client.get(ROOT + "/decisions/history").json()[0]["action"] == "answer"
    login(client, account()[0])
    assert not client.get(ROOT + "/decisions/history").json()


def test_safety_and_mail(client, account, monkeypatch):
    h, j, p, _ = ready_package(client, account, monkeypatch)
    row = prepare_application(client, h, j, p)
    pair_bot(client, h, monkeypatch)
    where = applications.c.id == UUID(row["id"])
    with engine.begin() as db:
        owner = db.scalar(sa.select(applications.c.candidate_id).where(where))
        db.execute(applications.update().where(where).values(state="queued"))
        db.execute(
            events.insert().values(
                candidate_id=owner,
                category="interview_invited",
                association="unmatched",
                evidence={"subject": "Private subject"},
            )
        )
    assert next(i for i in inbox(client) if i["id"] == row["id"])["lane"] == "waiting"
    with engine.begin() as db:
        db.execute(
            applications.update()
            .where(where)
            .values(state="submission_uncertain", attempted_at=now())
        )
        for _ in range(2):
            collect_application_events(db)
        bodies = list(
            db.scalars(sa.select(notifications.c.body).where(notifications.c.candidate_id == owner))
        )
    urgent = inbox(client)[0]
    assert urgent["priority"] == "Urgent"
    assert sum(urgent["key"] in b for b in bodies) == 1
    assert all("Private subject" not in b for b in bodies)
    message = next(i for i in inbox(client) if i["code"] == "association")
    assert act(client, h, message, "link", application_id=row["id"]).is_success
    invitation = next(i for i in inbox(client) if i["code"] == "invitation")
    assert act(client, h, invitation, "reviewed").is_success
    assert not any(i["code"] == "invitation" for i in inbox(client))
    assert act(client, h, urgent, "confirm", confirmed=True, reference=" ").status_code == 422
    assert act(
        client, h, urgent, "confirm", confirmed=True, reference="Receipt from test"
    ).is_success
    assert (
        act(client, h, urgent, "confirm", confirmed=True, reference="Duplicate").status_code == 409
    )
    assert any(i["action"] == "submitted" for i in client.get(ROOT + "/decisions/history").json())
    other = login(client, account()[0])
    assert act(client, other, message, "reject").status_code == 409


def test_changed_proposals_and_scope(client, account, monkeypatch):
    from app.models import facts

    h, j, p, _ = ready_package(client, account, monkeypatch)
    row = prepare_application(client, h, j, p)
    with engine.begin() as db:
        owner = db.scalar(
            sa.select(applications.c.candidate_id).where(applications.c.id == UUID(row["id"]))
        )
        for name in ("SQL", "Financial reporting"):
            db.execute(
                facts.insert().values(
                    candidate_id=owner, section="skills", status="pending", value={"name": name}
                )
            )
    proposals = [item for item in inbox(client) if item["code"] == "fact_review"]
    assert len(proposals) == 2
    with engine.begin() as db:
        db.execute(
            facts.update()
            .where(facts.c.id == UUID(proposals[0]["id"]))
            .values(value={"name": "Updated"})
        )
    assert act(client, h, proposals[0], "accept").status_code == 409
    assert act(client, h, proposals[1], "reject").is_success
    item = next(i for i in inbox(client) if i["code"] == "fact_review")
    assert item["key"] == proposals[0]["key"] and item["revision"] != proposals[0]["revision"]
    other = login(client, account(platform=True)[0])
    assert not any(i["key"] == item["key"] for i in inbox(client))
    assert act(client, other, item, "accept").status_code == 409


def test_one_time_answer_not_saved_and_history_bounded(client, account, monkeypatch):
    from app.candidate import version
    from app.decision_centre import HISTORY

    monkeypatch.setattr(config, "application_fixture_enabled", True)
    h, j, p, _ = ready_package(client, account, monkeypatch, FIXTURE)
    row = prepare_application(client, h, j, p, FIXTURE, method="fixture_playwright")
    first = next(i for i in inbox(client) if i["id"] == row["id"])
    assert act(client, h, first, "answer", answer=True).is_success
    assert client.get(ROOT + "/decisions/availability").json() is None
    with engine.begin() as db:
        owner = db.scalar(
            sa.select(applications.c.candidate_id).where(applications.c.id == UUID(row["id"]))
        )
        assert (
            screening.fixture_screening(db, owner, None, "Example AG")["screening"]["answer"]
            is None
        )
        for index in range(26):
            version(
                db, owner, HISTORY, {"label": str(index), "action": "accept", "href": "/profile"}
            )
    page = client.get(ROOT + "/decisions/history").json()
    assert len(page) == 25
    assert {item["id"] for item in page}.isdisjoint(
        {item["id"] for item in client.get(ROOT + "/decisions/history?offset=25").json()}
    )
