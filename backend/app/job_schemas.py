from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.candidate_schemas import Short, Strict

SourceName = Literal[
    "linkedin",
    "indeed",
    "stepstone",
    "greenhouse",
    "lever",
    "manual",
    "adzuna",
    "jooble",
    "arbeitnow",
    "personio",
    "rest",
    "mcp",
]
Link = Annotated[str, Field(min_length=8, max_length=2048)]
Clock = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class Posting(Strict):
    source: SourceName = "manual"
    source_url: Link | None = None
    external_id: Short | None = None
    employer: Short | None = None
    title: Short | None = None
    country: Short | None = None
    city: Short | None = None
    location: Short | None = None
    employment_type: Short | None = None
    work_arrangement: Short | None = None
    seniority: Short | None = None
    salary_min: float | None = Field(None, ge=0, le=1e10)
    salary_max: float | None = Field(None, ge=0, le=1e10)
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] | None = None
    salary_period: Short | None = None
    description: str | None = Field(None, min_length=1, max_length=45000)
    description_language: Short | None = None
    language_requirements: Short | None = None
    description_format: Literal["text", "html"] = "text"
    description_status: Literal["complete", "partial", "restricted"] | None = None
    extraction: Literal["labelled", "composite", "assisted"] | None = None
    publisher: Short | None = None
    integration_id: UUID | None = None
    remote_scope: Literal["country", "worldwide", "unknown"] | None = None
    requisition: Short | None = None
    ats: Short | None = None
    board: Short | None = None
    application_url: Link | None = None
    application_method: Literal["employer", "platform", "easy_apply", "unknown"] = "unknown"
    posted: date | None = None
    expires: date | None = None
    availability: Literal["active", "unknown", "closed", "removed", "temporarily_unavailable"] = (
        "unknown"
    )

    @model_validator(mode="after")
    def check_data(self):
        if not (self.source_url or (self.title and self.employer) or self.description):
            raise ValueError("Provide a source URL or both title and employer")
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_min > self.salary_max
        ):
            raise ValueError("Minimum salary exceeds maximum salary")
        return self


class Application(Strict):
    posting: Posting
    applied_on: date
    outcome: Literal[
        "submitted", "confirmed", "interview", "rejected", "offer", "withdrawn", "unknown"
    ] = "submitted"
    notes: str | None = Field(None, max_length=2500)


class Alert(Strict):
    content: str = Field(min_length=1, max_length=55000)
    source: SourceName | None = None
    format: Literal["text", "html", "eml"] = "text"


class Board(Strict):
    adapter: Literal["greenhouse", "lever", "careers"]
    account: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")]
    employer: Short
    country: Short | None = None
    region: Literal["global", "eu"] = "global"
    priority: int = Field(0, ge=0, le=100)
    enabled: bool = False
    authorized: bool = False

    @model_validator(mode="after")
    def check_authorization(self):
        if self.adapter == "greenhouse" and self.region != "global":
            raise ValueError("This Greenhouse adapter uses the global Job Board endpoint")
        if self.enabled and not self.authorized:
            raise ValueError("Confirm that this employer feed may be retrieved and stored")
        return self


class Sources(Strict):
    boards: list[Board] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def unique_boards(self):
        keys = {(item.adapter, item.region, item.account.casefold()) for item in self.boards}
        if len(keys) != len(self.boards):
            raise ValueError("Each employer feed must be unique")
        return self


class SearchQuery(Strict):
    keywords: Short
    adapter: Literal["greenhouse", "lever"] | None = None
    country: Short | None = None
    location: Short | None = None
    employment_type: Short | None = None
    work_arrangement: Short | None = None
    max_age_hours: int | None = Field(None, ge=1, le=8760)
    priority: int = Field(0, ge=0, le=100)
    enabled: bool = True


class DiscoveryLimits(Strict):
    max_sources: int = Field(6, ge=1, le=12)
    max_queries: int = Field(12, ge=1, le=50)
    max_listings_per_source: int = Field(100, ge=1, le=250)
    max_new: int = Field(100, ge=1, le=500)
    max_requests: int = Field(8, ge=1, le=20)
    duration_seconds: int = Field(90, ge=10, le=150)
    timeout_seconds: int = Field(10, ge=2, le=20)
    max_response_kb: int = Field(2048, ge=32, le=4096)
    retries: int = Field(1, ge=0, le=2)
    cooldown_seconds: int = Field(30, ge=0, le=3600)


class DiscoverySchedule(Strict):
    enabled: bool = False
    mode: Literal["interval", "daily"] = "interval"
    interval_minutes: int = Field(240, ge=15, le=1440)
    timezone: Short = "UTC"
    from_time: Clock = "00:00"
    until_time: Clock = "23:59"

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("Use a valid IANA timezone") from None
        return value


class Reason(Strict):
    reason: str = Field("", max_length=1000)


class Separation(Strict):
    listing_id: UUID
