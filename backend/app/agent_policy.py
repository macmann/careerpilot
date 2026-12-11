"""Shared policy for the coordinator and existing workers."""

from datetime import time
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import sqlalchemy as sa
from pydantic import Field, field_validator, model_validator

from app.agent_models import agents, stages
from app.candidate_schemas import Strict
from app.db import now
from app.platform_services import shared

MODES = ("discovery", "assessment", "preparation", "supervised", "authorized")


class AgentPolicy(Strict):
    mode: Literal["discovery", "assessment", "preparation", "supervised", "authorized"] = (
        "supervised"
    )
    timezone: str = "Europe/Berlin"
    weekdays: set[int] = Field(default_factory=lambda: set(range(7)), min_length=1, max_length=7)
    from_time: time = time(6)
    until_time: time = time(22)
    discovery_minutes: int = Field(240, ge=15, le=1440)
    employer_feed_minutes: int = Field(240, ge=15, le=1440)
    new_vacancy_limit: int = Field(150, ge=1, le=1000)
    assessment_limit: int = Field(50, ge=1, le=300)
    document_limit: int = Field(20, ge=1, le=150)
    application_limit: int = Field(20, ge=1, le=100)
    submission_limit: int = Field(5, ge=1, le=20)
    pending_limit: int = Field(20, ge=1, le=100)
    fixture_authorized: bool = False
    fixture_interview_available: bool | None = None

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("Choose a valid IANA timezone") from error
        return value

    @field_validator("weekdays")
    @classmethod
    def known_days(cls, value):
        if not value <= set(range(7)):
            raise ValueError("Use weekdays 0 through 6")
        return value

    @field_validator("from_time", "until_time")
    @classmethod
    def local_clock(cls, value):
        if value.tzinfo is not None:
            raise ValueError("Enter local operating hours")
        return value

    @model_validator(mode="after")
    def verify_opt_in(self):
        if self.mode == "authorized" and not self.fixture_authorized:
            raise ValueError("Explicitly authorize automatic controlled fixture submissions")
        return self


def policy_limits(db):
    row = shared(db, "policy")
    return (
        row.value
        if row
        else {
            "maximum_mode": "supervised",
            "daily_vacancies": 150,
            "daily_applications": 5,
        }
    )


def effective_agent_policy(db, preferences):
    policy = AgentPolicy.model_validate(preferences)
    limits = policy_limits(db)
    return policy.model_copy(
        update={
            "mode": MODES[min(MODES.index(policy.mode), MODES.index(limits["maximum_mode"]))],
            "new_vacancy_limit": min(policy.new_vacancy_limit, limits["daily_vacancies"]),
            "application_limit": min(policy.application_limit, limits["daily_applications"]),
            "submission_limit": min(policy.submission_limit, limits["daily_applications"]),
        }
    )


def get_agent(db, owner):
    return (
        db.execute(sa.select(agents).where(agents.c.candidate_id == owner)).mappings().one_or_none()
    )


def in_window(policy, instant):
    from datetime import timedelta

    local = instant.astimezone(ZoneInfo(policy.timezone))
    clock = local.time()
    day = local.weekday()
    if policy.from_time == policy.until_time:
        return day in policy.weekdays
    if policy.from_time < policy.until_time:
        return day in policy.weekdays and policy.from_time <= clock < policy.until_time
    if clock < policy.until_time:
        return (local - timedelta(days=1)).weekday() in policy.weekdays
    return day in policy.weekdays and clock >= policy.from_time


def permits(db, owner, stage):
    row = get_agent(db, owner)
    if not row or row.state != "active":
        return False
    policy = effective_agent_policy(db, row.policy)
    if stage in {"discovery", "gmail"}:
        return True
    minimum = {"assessment": 1, "documents": 2, "application": 3, "submission": 3}
    return MODES.index(policy.mode) >= minimum[stage] and in_window(policy, now())


def managed_application(db, identifier):
    return db.scalar(
        sa.select(
            sa.exists().where(
                stages.c.application_id == identifier, stages.c.stage == "application"
            )
        )
    )
