from typing import Annotated, Literal

from pydantic import Field, SecretStr, model_validator

from app.candidate_schemas import Short, Strict

Country = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
Provider = Literal[
    "adzuna", "jooble", "arbeitnow", "greenhouse", "lever", "personio", "rest", "mcp", "gmail"
]
Path = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*$", max_length=160)]


class City(Strict):
    name: Short
    radius_km: int = Field(0, ge=0, le=250)


class Target(Strict):
    country: Country
    nationwide: bool = True
    cities: list[City] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def require_city(self):
        if not self.nationwide and not self.cities:
            raise ValueError("Add a city or enable nationwide search")
        if len({city.name.casefold() for city in self.cities}) != len(self.cities):
            raise ValueError("A city can appear only once per country")
        return self


class Geography(Strict):
    targets: list[Target] = Field(default_factory=list, max_length=20)
    work_arrangements: list[Literal["onsite", "hybrid", "remote"]] = Field(
        default_factory=list, max_length=3
    )
    remote_scope: Literal["any", "target_countries", "worldwide"] = "target_countries"
    willing_to_relocate: bool = False

    @model_validator(mode="after")
    def unique_countries(self):
        if len({target.country for target in self.targets}) != len(self.targets):
            raise ValueError("A country can appear only once")
        return self


class FieldMap(Strict):
    items: Path = "jobs"
    title: Path = "title"
    employer: Path = "employer"
    location: Path = "location"
    country: Path = "country"
    url: Path = "url"
    id: Path = "id"
    description: Path = "description"
    requisition: Path = "requisition"
    application_url: Path = "application_url"


class IntegrationSettings(Strict):
    country: Country | None = None
    endpoint: str | None = Field(None, max_length=500)
    company: Short | None = None
    board_account: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")] | None = None
    board_region: Literal["global", "eu"] = "global"
    max_detail_requests: int = Field(0, ge=0, le=5)
    priority: int = Field(0, ge=0, le=100)
    timeout_seconds: int = Field(8, ge=2, le=15)
    max_pages: int = Field(2, ge=1, le=10)
    page_size: int = Field(25, ge=1, le=50)
    daily_limit: int | None = Field(None, ge=1, le=100000)
    monthly_limit: int | None = Field(None, ge=1, le=1000000)
    cost_per_request_usd: float | None = Field(None, ge=0, le=100)
    auth: Literal["none", "bearer"] = "none"
    search_tool: Short | None = None
    detail_tool: Short | None = None
    query_parameter: Path = "query"
    location_parameter: Path = "location"
    country_parameter: Path = "country"
    page_parameter: Path = "page"
    detail_id_parameter: Path = "id"
    mapping: FieldMap = Field(default_factory=FieldMap)
    client_id: Short | None = None
    mailbox_email: Short | None = None
    monitor: bool = False
    interval_minutes: int = Field(15, ge=5, le=1440)
    lookback_days: int = Field(7, ge=1, le=30)
    max_messages: int = Field(20, ge=1, le=50)
    max_message_kb: int = Field(256, ge=16, le=1024)
    included_labels: list[Short] = Field(default_factory=list, max_length=10)
    excluded_labels: list[Short] = Field(default_factory=list, max_length=10)
    senders: list[Short] = Field(default_factory=list, max_length=10)
    allow_ai_alert_title_parsing: bool = False
    subject_keywords: list[Short] = Field(default_factory=list, max_length=10)

    recruitment_monitor: bool = False
    recruitment_interval_minutes: int = Field(15, ge=5, le=1440)
    recruitment_lookback_days: int = Field(14, ge=1, le=30)
    recruitment_max_messages: int = Field(20, ge=1, le=50)
    recruitment_labels: list[Short] = Field(default_factory=list, max_length=10)
    recruitment_excluded_labels: list[Short] = Field(default_factory=list, max_length=10)
    recruitment_senders: list[Short] = Field(default_factory=list, max_length=10)
    recruitment_subjects: list[Short] = Field(default_factory=list, max_length=10)
    recruitment_automatic_matching: bool = True
    recruitment_ai: bool = False
    recruitment_subject_retention_days: int = Field(30, ge=1, le=365)


class IntegrationInput(Strict):
    provider: Provider
    name: Short
    enabled: bool = False
    authorized: bool = False
    settings: IntegrationSettings = Field(default_factory=IntegrationSettings)
    application_id: SecretStr | None = Field(None, min_length=1, max_length=500)
    secret: SecretStr | None = Field(None, min_length=1, max_length=4096)

    @model_validator(mode="after")
    def enabled_requires_permission(self):
        if self.enabled and not self.authorized:
            raise ValueError("Confirm permission to retrieve and retain data from this provider")
        return self


class ConnectionTest(Strict):
    keywords: Short = "software"
    location: Short | None = None


class ToolTest(Strict):
    keywords: Short
    location: Short | None = None
