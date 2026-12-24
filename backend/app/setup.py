"""Guided setup composes existing candidate domains in one locked transaction."""

from datetime import time
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, ValidationError

from app import agent_api, assessment_api, assessment_store, integration_api
from app.agent_policy import MODES, AgentPolicy, effective_agent_policy, get_agent, policy_limits
from app.agent_service import readiness
from app.candidate import (
    VERIFIED,
    candidate,
    configuration,
    fingerprint,
    scope,
    set_config,
    summary,
    version,
)
from app.candidate_schemas import Jobs, Strict
from app.db import audit, config, owned
from app.geography import Geography, locations
from app.models import ai_jobs, facts, runs
from app.resources import read_settings
from app.security import DB, Actor

router = APIRouter(prefix="/profile/setup")
STEPS = (1, 5, 8, 10)


def position(profile, configured):
    progress = profile["onboarding"]
    if "guided_step" in progress:
        return progress["guided_step"]
    if progress["confirmed"]:
        return 4
    checks = profile["checks"]
    if not all(checks[k] for k in ("personal_details", "professional_history", "languages")) or (
        profile["pending_count"]
        or profile["reconfirmation_count"]
        or (profile["cv_analysis"] and profile["cv_analysis"]["status"] != "succeeded")
    ):
        return 1
    if not checks["target_roles"] or not checks["professional_threshold"]:
        return 2
    return 3 if not configured or progress["step"] < 9 else 4


def snapshot(db, actor, owner, *, compact=False):
    profile = summary(db, owner)
    progress = profile["onboarding"]
    row = get_agent(db, owner)
    policy = AgentPolicy.model_validate(row.policy) if row else AgentPolicy()
    assessment = assessment_store.settings_for(db, owner)
    maximum = MODES.index(policy_limits(db)["maximum_mode"])
    step = position(profile, row is not None)
    values = {
        "jobs": configuration(db, owner, "jobs"),
        "instructions": configuration(db, owner, "instructions")["text"],
        "locations": locations(db, owner).model_dump(mode="json"),
        "minimum": profile["threshold"],
        "policy": policy.model_dump(mode="json"),
        "effective": effective_agent_policy(db, policy).model_dump(mode="json"),
        "state": row.state if row else "unconfigured",
        "consent": assessment.consent,
        "confirmed": progress["confirmed"],
        "completed": progress.get(
            "completed", [1, 2, 3, 4] if progress["confirmed"] else list(range(1, step))
        ),
        "modes": [m for m in ("assessment", "preparation") if MODES.index(m) <= maximum],
    }
    if compact:
        # Home already subscribes to agent readiness. Skip evidence, AI instructions and review hashes.
        return {
            "step": step,
            **{
                key: values[key]
                for key in (
                    "confirmed",
                    "state",
                    "jobs",
                    "locations",
                    "minimum",
                    "effective",
                    "policy",
                )
            },
        }
    # Fact edits are saved separately. Do not invalidate an in-progress goals draft.
    revision = fingerprint([values, progress])
    records = db.execute(
        sa.select(facts.c.section, facts.c.status, facts.c.value)
        .where(scope(facts, owner), facts.c.status.in_((*VERIFIED, "pending")))
        .order_by(facts.c.id)
    ).mappings()
    groups = {}
    for item in records:
        group = groups.setdefault(item.section, {"pending": 0, "verified": []})
        if item.status == "pending":
            group["pending"] += 1
        else:
            group["verified"].append(item.value)
    issues = readiness(db, actor, owner, policy)
    return {
        **values,
        "revision": revision,
        "step": step,
        "profile": profile,
        "groups": groups,
        "issues": issues,
        "notifications": read_settings(db, actor).notifications_enabled,
        "upload_mb": config.max_upload_size_mb,
        "review": fingerprint([revision, groups, str(profile["active_cv"]), issues]),
    }


def public_setup(state):
    fields = {
        "mode",
        "timezone",
        "weekdays",
        "from_time",
        "until_time",
        "discovery_minutes",
        "new_vacancy_limit",
        "assessment_limit",
        "document_limit",
    }
    for key in ("policy", "effective"):
        state[key] = {k: v for k, v in state[key].items() if k in fields}
    return state


@router.get("")
def setup(actor: Actor, db: DB):
    return public_setup(snapshot(db, actor, candidate(db, actor)))


@router.get("/home")
def home(actor: Actor, db: DB):
    return public_setup(snapshot(db, actor, candidate(db, actor), compact=True))


@router.get("/processing")
def processing(actor: Actor, db: DB):
    owner = candidate(db, actor)
    return [
        dict(row)
        for row in db.execute(
            sa.select(
                runs.c.id, runs.c.run_type, runs.c.status, runs.c.correlation_id, ai_jobs.c.cv_id
            )
            .join(ai_jobs)
            .where(
                owned(runs, actor),
                scope(ai_jobs, owner),
                runs.c.run_type.in_(("cv-extraction", "cv-parsing", "preference-interpretation")),
            )
            .order_by(runs.c.created_at.desc())
            .limit(10)
        ).mappings()
    ]


class Preferences(Strict):
    revision: str
    instructions: str | None = Field(None, max_length=12000)
    jobs: Jobs | None = None
    locations: Geography | None = None
    minimum: int | None = Field(None, ge=0, le=100)
    mode: Literal["assessment", "preparation"] | None = None
    document_limit: int | None = Field(None, ge=1, le=150)
    consent: bool | None = None
    from_time: time | None = None
    until_time: time | None = None
    weekdays: set[int] | None = None


class GuidedSave(Preferences):
    step: int = Field(ge=1, le=4)
    complete: Literal[1, 2, 3, 4] | None = None
    review: str | None = None


def apply_preferences(data: Preferences, request, actor, db):
    owner = candidate(db, actor, lock=True, create=True)
    current = snapshot(db, actor, owner)
    if data.revision != current["revision"]:
        raise HTTPException(409, "Setup changed elsewhere. Reload before saving.")
    if (
        isinstance(data, GuidedSave)
        and data.complete == 4
        and (
            data.review != current["review"]
            or data.model_fields_set - {"step", "revision", "complete", "review"}
        )
    ):
        raise HTTPException(409, "Your details changed. Reload and review them again.")
    if data.instructions is not None:
        instructions = configuration(db, owner, "instructions")
        set_config("instructions", {**instructions, "text": data.instructions}, request, actor, db)
    if data.jobs and data.jobs.model_dump(mode="json") != current["jobs"]:
        set_config("jobs", data.jobs.model_dump(mode="json"), request, actor, db)
    if data.locations and data.locations.model_dump(mode="json") != current["locations"]:
        integration_api.save_locations(data.locations, request, actor, db)
    if data.minimum is not None and data.minimum != current["minimum"]:
        set_config("professional-threshold", {"minimum": data.minimum}, request, actor, db)
    changes = data.model_dump(
        mode="json",
        exclude_none=True,
        include={"mode", "document_limit", "from_time", "until_time", "weekdays"},
    )
    if changes or data.consent is not None:
        if current["state"] == "active" or current["policy"]["mode"] == "authorized":
            raise HTTPException(
                409, "Review this existing agent in Settings before changing automation."
            )
        if changes:
            policy = {**current["policy"], **changes}
            if policy["mode"] not in current["modes"]:
                raise HTTPException(
                    409, "Choose an available automation mode before changing its schedule."
                )
            if data.document_limit is not None and policy["mode"] != "preparation":
                raise HTTPException(409, "Document limits require preparation mode.")
            try:
                validated = AgentPolicy.model_validate(policy)
            except ValidationError:
                raise HTTPException(422, "Select operating days and valid local hours.") from None
            if policy != current["policy"] or current["state"] == "unconfigured":
                agent_api.save(validated, request, db, actor)
        if data.consent is not None and data.consent != current["consent"]:
            settings = assessment_store.settings_for(db, owner)
            settings.consent = data.consent
            if not data.consent:
                settings.automatic = False
            assessment_api.update_settings(settings, request, actor, db)
    return owner, current


@router.put("/preferences")
def update_preferences(data: Preferences, request: Request, actor: Actor, db: DB):
    owner, previous = apply_preferences(data, request, actor, db)
    result = snapshot(db, actor, owner)
    if previous["confirmed"] and not result["jobs"]["roles"]:
        raise HTTPException(409, "Keep at least one target role.")
    return public_setup(result)


@router.put("")
def save(data: GuidedSave, request: Request, actor: Actor, db: DB):
    owner, current = apply_preferences(data, request, actor, db)
    profile = summary(db, owner)
    checks = profile["checks"]
    done = set(current["completed"])
    if data.complete == 1 and (
        not all(checks[k] for k in ("personal_details", "professional_history", "languages"))
        or profile["pending_count"]
        or profile["reconfirmation_count"]
        or (profile["cv_analysis"] and profile["cv_analysis"]["status"] != "succeeded")
    ):
        raise HTTPException(
            409,
            "Verify personal details, professional experience or skills and a language. Review outstanding facts.",
        )
    if data.complete == 2 and not (checks["target_roles"] and checks["professional_threshold"]):
        raise HTTPException(409, "Add a target role and confirm a match threshold.")
    if data.complete == 3 and not get_agent(db, owner) and current["modes"]:
        raise HTTPException(409, "Choose how JobRovo should help.")
    if (
        isinstance(data, GuidedSave)
        and data.complete == 4
        and (not profile["ready_for_assessment"] or not {1, 2, 3} <= done)
    ):
        raise HTTPException(409, "Finish the required steps and review outstanding facts first.")
    if data.complete:
        done.add(data.complete)
    progress = {
        "step": STEPS[data.step - 1],
        "guided_step": data.step,
        "completed": sorted(done),
        "confirmed": current["confirmed"] or data.complete == 4,
    }
    number = version(db, owner, "onboarding", progress)
    audit(
        db,
        request.state.correlation,
        "candidate.setup_saved",
        "candidate",
        actor,
        owner,
        {"step": data.step, "version": number},
    )
    return public_setup(snapshot(db, actor, owner))


class Activation(Strict):
    review: str


@router.post("/activate")
def activate(data: Activation, request: Request, actor: Actor, db: DB):
    owner = candidate(db, actor, lock=True)
    current = snapshot(db, actor, owner)
    if (
        not current["confirmed"]
        or data.review != current["review"]
        or current["state"] not in ("stopped", "paused")
        or current["policy"]["mode"] not in current["modes"]
    ):
        raise HTTPException(
            409, "Review the saved setup and available automation choices before activating."
        )
    return agent_api.control("activate", request, db, actor)
