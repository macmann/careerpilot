"""Conservative screening for the one documented fixture question."""

from datetime import datetime

import sqlalchemy as sa
from fastapi import HTTPException

from app.candidate import VERIFIED, fingerprint, reconfirmation, scope, snapshot
from app.db import now
from app.document_content import approved_facts
from app.models import facts

QUESTION = "Are you available for a follow-up interview?"
CATEGORY = "interview-availability"


def fixture_screening(db, owner, answer, employer=None):
    identity = next(
        (fact["value"] for fact in approved_facts(db, owner) if fact["section"] == "personal"), {}
    )
    if not identity.get("full_name") or not identity.get("email"):
        raise HTTPException(409, "Verify your name and email in Candidate Profile")
    if answer is None:
        revision = snapshot(db, owner, "active-master-cv")
        candidates = list(
            db.execute(
                sa.select(facts.c.id, facts.c.value).where(
                    scope(facts, owner),
                    facts.c.status.in_(VERIFIED),
                    ~reconfirmation(owner, revision),
                    facts.c.section == "screening-answers",
                    facts.c.value["category"].as_string() == CATEGORY,
                )
            ).mappings()
        )
        matching = [
            fact
            for fact in candidates
            if fact.value.get("answer_type") == "boolean"
            and isinstance(fact.value.get("answer"), bool)
            and "careerpilot-fixture" in fact.value.get("contexts", [])
            and not fact.value.get("instructions")
        ]
        if len(matching) == 1:
            answer = {"value": matching[0].value["answer"], "source": str(matching[0].id)}
        elif not candidates and employer:
            saved = saved_answer(db, owner)
            if saved and saved["active"] and saved["employer"] == employer:
                answer = {"value": saved["answer"], "source": f"availability:{saved['revision']}"}
    else:
        answer = {"value": answer, "source": "candidate"}
    return {
        "identity": {"full_name": identity["full_name"], "email": identity["email"]},
        "screening": {"question": QUESTION, "answer": answer},
    }


def reusable_context(db, owner):
    rows = db.execute(
        sa.select(facts.c.id, facts.c.updated_at)
        .where(scope(facts, owner), facts.c.status.in_(VERIFIED))
        .order_by(facts.c.id)
    )
    cv = snapshot(db, owner, "active-master-cv")
    return fingerprint([cv.version if cv else None, [(str(k), str(v)) for k, v in rows]])


DOMAIN = "fixture-interview-availability"


def saved_answer(db, owner):
    record = snapshot(db, owner, DOMAIN)
    if not record or not record.value:
        return None
    data = record.value
    return {
        **data,
        "revision": record.version,
        "active": data["question"] == QUESTION
        and data["context"] == reusable_context(db, owner)
        and datetime.fromisoformat(data["expires"]) > now(),
    }
