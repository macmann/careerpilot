"""Conservative screening for the one documented fixture question."""

import sqlalchemy as sa
from fastapi import HTTPException

from app.candidate import VERIFIED, reconfirmation, scope, snapshot
from app.document_content import approved_facts
from app.models import facts

QUESTION = "Are you available for a follow-up interview?"
CATEGORY = "interview-availability"


def fixture_screening(db, owner, answer):
    identity = next(
        (fact["value"] for fact in approved_facts(db, owner) if fact["section"] == "personal"), {}
    )
    if not identity.get("full_name") or not identity.get("email"):
        raise HTTPException(409, "Verify your name and email in Candidate Profile")
    if answer is None:
        revision = snapshot(db, owner, "active-master-cv")
        candidates = db.execute(
            sa.select(facts.c.id, facts.c.value).where(
                scope(facts, owner),
                facts.c.status.in_(VERIFIED),
                ~reconfirmation(owner, revision),
                facts.c.section == "screening-answers",
                facts.c.value["category"].as_string() == CATEGORY,
            )
        ).mappings()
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
    else:
        answer = {"value": answer, "source": "candidate"}
    return {
        "identity": {"full_name": identity["full_name"], "email": identity["email"]},
        "screening": {"question": QUESTION, "answer": answer},
    }
