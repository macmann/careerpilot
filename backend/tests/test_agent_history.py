"""Regression coverage for candidate inboxes with accumulated execution history."""

# ruff: noqa: F811
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from test_applications import ROOT, prepare_application, ready_package
from test_foundation import account, client, login, migrated  # noqa: F401
from test_recruitment import pair_bot

from app import browser_api
from app.application_models import application_events, applications
from app.assessment_models import assessment_runs
from app.db import config, engine, now
from app.document_models import document_runs
from app.models import profiles, runs
from app.recruitment_models import notifications
from app.telegram_delivery import collect_decisions

AGENT = ROOT + "/agent"


def add_run(db, owner, table, when, blocked, identifier=None):
    profile = db.execute(sa.select(profiles).where(profiles.c.id == owner)).one()
    execution = uuid4()
    db.execute(
        runs.insert().values(
            id=execution,
            user_id=profile.owner_user_id,
            workspace_id=profile.workspace_id,
            run_type="job-assessment" if table is assessment_runs else "document-preparation",
            status="succeeded",
            trigger_type="manual",
            correlation_id=uuid4(),
            created_at=when,
        )
    )
    db.execute(
        table.insert().values(
            id=identifier or uuid4(),
            candidate_id=owner,
            execution_id=execution,
            configuration={},
            created_at=when,
            report={"items": [{"state": "budget_blocked" if blocked else "ready"}]},
        )
    )
    return str(execution)


def new_profile(client, account):
    email, user, _ = account
    headers = login(client, email)
    response = client.post(
        ROOT + "/profile/knowledge/skills", headers=headers, json={"value": {"name": "Accounting"}}
    )
    assert response.is_success
    with engine.begin() as db:
        return db.scalar(sa.select(profiles.c.id).where(profiles.c.owner_user_id == user))


def inbox(client):
    response = client.get(AGENT + "/action-required")
    assert response.is_success, response.text
    return response.json()


@pytest.mark.parametrize(
    "first,second",
    [(assessment_runs, document_runs), (document_runs, assessment_runs)],
    ids=["assessment", "documents"],
)
def test_latest_budget(client, account, first, second):
    member = account()
    owner = new_profile(client, member)

    def blockers():
        items = inbox(client)
        assert all(i["lane"] == "waiting" for i in items if i["state"] == "budget_blocked")
        return {i["id"] for i in items if i["state"] == "budget_blocked"}

    assert not blockers()
    instant = now()
    with engine.begin() as db:
        old = add_run(db, owner, first, instant, True, UUID(int=uuid4().int >> 1))
    assert blockers() == {old}
    with engine.begin() as db:
        add_run(db, owner, first, instant, False, UUID(int=uuid4().int | (1 << 127)))
    assert not blockers()
    with engine.begin() as db:
        latest = add_run(db, owner, first, instant + timedelta(seconds=1), True)
        add_run(db, owner, second, instant, False)
        other = add_run(db, owner, second, instant + timedelta(seconds=1), True)
    assert blockers() == {latest, other}
    colleague = new_profile(client, account(workspace=member[2]))
    assert not blockers()
    with engine.begin() as db:
        foreign = add_run(db, colleague, first, instant + timedelta(seconds=2), True)
    assert blockers() == {foreign}
    login(client, member[0])
    assert blockers() == {latest, other}


@pytest.mark.parametrize("route", ["events", "browser-capacity"])
def test_private_routes(client, account, route):
    path = AGENT + "/" + route
    assert client.get(path).status_code == 401
    login(client, account()[0])
    assert client.get(path).is_success


def test_capacity(client, account, monkeypatch):
    login(client, account()[0])
    path = AGENT + "/browser-capacity"
    monkeypatch.setattr(config, "application_fixture_enabled", False)
    monkeypatch.setattr(
        browser_api, "runtime", lambda *a, **kw: pytest.fail("Disabled browser was contacted")
    )
    assert client.get(path).json() == {
        "limit": 0,
        "available": 0,
        "status": "disabled",
        "queued": 0,
    }
    monkeypatch.setattr(config, "application_fixture_enabled", True)

    def runtime(method, path, timeout):
        assert (method, path, timeout) == ("GET", "/capacity", 2)
        if available is None:
            raise HTTPException(503)
        return SimpleNamespace(json=lambda: {"available": available, "limit": 1})

    monkeypatch.setattr(browser_api, "runtime", runtime)
    for available, status in [(1, "available"), (0, "busy"), (None, "unavailable")]:
        assert client.get(path).json() == {
            "limit": 1,
            "available": available or 0,
            "status": status,
            "queued": 0,
        }


def populate_history(db, identifier):
    """Populate an isolated application with real discovery records but no worker dispatch."""
    from app.job_schemas import Posting
    from app.job_store import persist

    row = (
        db.execute(sa.select(applications).where(applications.c.id == identifier)).mappings().one()
    )
    owner = row.candidate_id
    db.execute(sa.select(profiles.c.id).where(profiles.c.id == owner).with_for_update())
    for i in range(100):
        post = Posting(
            source="greenhouse",
            external_id=str(9000 + i),
            source_url=f"https://boards.greenhouse.io/history-test/jobs/{9000 + i}",
            title=f"Analyst {i}",
            employer=f"Company {i}",
            description="Prepare monthly financial reports and review quarterly revenue forecasts. "
            * 6,
            description_status="complete",
            availability="active",
        )
        assert persist(db, owner, post, "api")["new_vacancies"] == 1
    instant = now()
    for table in (assessment_runs, document_runs):
        for i in range(3):
            add_run(
                db,
                owner,
                table,
                instant + timedelta(seconds=i),
                i == 0 or (i == 2 and table is document_runs),
            )
    # A previous cancellation may coexist with a new attempt on the same job.
    db.execute(
        applications.insert().values(
            candidate_id=owner,
            job_id=row.job_id,
            package_id=row.package_id,
            destination_key=row.destination_key,
            manifest_key=row.manifest_key,
            manifest=row.manifest,
            state="cancelled",
            finished_at=instant,
        )
    )
    db.execute(
        applications.update()
        .where(applications.c.id == identifier)
        .values(state="submission_uncertain", attempted_at=instant)
    )
    db.execute(
        application_events.insert(),
        [
            {
                "candidate_id": owner,
                "application_id": identifier,
                "event": "prepared" if i < 104 else "submission_uncertain",
                "details": {"ordinal": i},
                "created_at": instant + timedelta(seconds=i),
            }
            for i in range(105)
        ],
    )
    return owner


def test_accumulated_history(client, account, monkeypatch):
    member = account()
    h, j, p, _ = ready_package(client, lambda: member, monkeypatch)
    row = prepare_application(client, h, j, p)
    identifier = UUID(row["id"])
    pair_bot(client, h, monkeypatch)
    with engine.begin() as db:
        owner = populate_history(db, identifier)
    assert client.get(AGENT).is_success
    assert client.get(ROOT + "/profile/setup/home").is_success
    assert client.get(AGENT + "/outcomes?days=30").is_success
    assert client.get(ROOT + "/jobs?limit=100").json()["total"] >= 100
    items = inbox(client)
    assert items[0]["state"] == "submission_uncertain"
    assert len({item["key"] for item in items}) == len(items)
    assert [i["state"] for i in items if i["lane"] == "attention"] == ["submission_uncertain"]
    assert [i["state"] for i in items if i["lane"] == "waiting"] == ["budget_blocked"]
    assert inbox(client) == items
    assert any(
        item["action"] == "cancelled" for item in client.get(ROOT + "/decisions/history").json()
    )
    with engine.begin() as db:
        collect_decisions(db)
        collect_decisions(db)
        messages = list(
            db.scalars(sa.select(notifications.c.body).where(notifications.c.candidate_id == owner))
        )
    assert sum(items[0]["key"] in body for body in messages) == 1
    assert not any(items[1]["key"] in body for body in messages)
    events = client.get(AGENT + "/events").json()
    assert len(events) == 100
    assert set(events[0]) == {"id", "application_id", "job_id", "event", "details", "created_at"}
    assert all(event["application_id"] == row["id"] and event["job_id"] == j for event in events)
    assert [event["details"]["ordinal"] for event in events] == list(range(104, 4, -1))
    login(client, account(workspace=member[2])[0])
    assert not inbox(client)
    assert client.get(AGENT + "/events").json() == []
    assert client.get(ROOT + "/decisions/history").json() == []


def test_capacity_counts_only_own_browser_queue(client, account, monkeypatch):
    member = account()
    h, j, p, _ = ready_package(client, lambda: member, monkeypatch)
    row = prepare_application(client, h, j, p)
    monkeypatch.setattr(config, "application_fixture_enabled", False)
    for method, expected in [
        ("manual", 0),
        ("fixture_api", 0),
        ("fixture_adaptive", 1),
        ("fixture_playwright", 1),
    ]:
        with engine.begin() as db:
            db.execute(
                applications.update()
                .where(applications.c.id == UUID(row["id"]))
                .values(state="queued", manifest={**row["manifest"], "method": method})
            )
        assert client.get(AGENT + "/browser-capacity").json() == {
            "status": "disabled",
            "limit": 0,
            "available": 0,
            "queued": expected,
        }
    login(client, account(workspace=member[2])[0])
    assert client.get(AGENT + "/browser-capacity").json()["queued"] == 0
