import re
from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


Short = Annotated[str, Field(min_length=1, max_length=250)]
Long = Annotated[str, Field(min_length=1, max_length=5000)]


MONTHS = {
    label: i
    for i, labels in enumerate(
        (
            "jan january januar jän jänner",
            "feb february februar",
            "mar march mär märz maerz mrz",
            "apr april",
            "may mai",
            "jun june juni",
            "jul july juli",
            "aug august",
            "sep sept september",
            "oct october okt oktober",
            "nov november",
            "dec december dez dezember",
        ),
        1,
    )
    for label in labels.split()
}


def validate_partial_date(value):
    text = str(value).strip().casefold()
    parts = re.split(r"[.,\s]+", text)
    if len(parts) in (2, 3) and parts[-1].isdigit() and len(parts[-1]) == 4:
        if parts[0] in MONTHS:
            text = f"{parts[-1]}-{MONTHS[parts[0]]:02}" + (
                f"-{parts[1].zfill(2)}" if len(parts) == 3 else ""
            )
        elif parts[1] in MONTHS and len(parts) == 3:
            text = f"{parts[2]}-{MONTHS[parts[1]]:02}-{parts[0].zfill(2)}"
        elif len(parts) == 3 and text.count(".") == 2:
            text = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
    if not re.fullmatch(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?", text):
        raise ValueError("Enter a year, month and year (Oct 2026), or an exact date (2026-10-15)")
    try:
        date.fromisoformat(text + "-01" * (2 - text.count("-")))
    except ValueError:
        raise ValueError("Check the year, month and day against the calendar") from None
    return text


PartialDate = Annotated[
    str, BeforeValidator(validate_partial_date), Field(json_schema_extra={"format": "partial-date"})
]


class Dated(Strict):
    @model_validator(mode="before")
    @classmethod
    def ongoing(cls, data):
        if isinstance(data, dict):
            for field in ("end", "completion"):
                if field in cls.model_fields and str(data.get(field)).strip().casefold() in {
                    "present",
                    "current",
                    "ongoing",
                    "heute",
                    "bis heute",
                    "aktuell",
                    "laufend",
                    "jetzt",
                }:
                    return {
                        **data,
                        field: None,
                        **({"current": True} if field == "end" else {"status": "ongoing"}),
                    }
        return data

    @model_validator(mode="after")
    def check_range(self):
        if getattr(self, "current", False):
            self.end = None
        for first, last in (
            ("start", "end"),
            ("start", "completion"),
            ("issued", "expires"),
            ("examined", "expires"),
        ):
            a, b = getattr(self, first, None), getattr(self, last, None)
            if a and b:
                length = min(len(a), len(b))
                if a[:length] > b[:length]:
                    raise ValueError(
                        f"{last.capitalize()} date cannot be earlier than {first} date"
                    )
        return self


Level = Literal[
    "none", "A1", "A2", "B1", "B2", "C1", "C2", "native", "fluent", "professional", "unknown"
]
Decision = Literal["review", "fail", "pass"]


class Personal(Strict):
    full_name: Short
    preferred_name: Short | None = None
    email: EmailStr | None = None
    phone: Short | None = None
    country: Short | None = None
    city: Short | None = None
    postal_code: Short | None = None
    headline: Short | None = None
    summary: Long | None = None
    links: list[Short] = Field(default_factory=list, max_length=20)
    application_language: Short | None = None


class DetailedRole(Dated):
    industry: Short | None = None

    @field_validator(
        "responsibilities", "achievements", "outcomes", check_fields=False, mode="before"
    )
    @classmethod
    def bullets(cls, value):
        if isinstance(value, list) and all(isinstance(line, str) for line in value):
            return "\n".join(value) or None
        return value


class Employment(DetailedRole):
    company: Short
    title: Short
    employment_type: Short | None = None
    country: Short | None = None
    location: Short | None = None
    start: PartialDate | None = None
    end: PartialDate | None = None
    current: bool = False
    responsibilities: Long | None = None
    achievements: Long | None = None
    skills: list[Short] = Field(default_factory=list, max_length=50)
    projects: list[Short] = Field(default_factory=list, max_length=50)


class Education(Dated):
    institution: Short
    qualification: Short
    field: Short | None = None
    country: Short | None = None
    start: PartialDate | None = None
    completion: PartialDate | None = None
    status: Short | None = None
    recognition: Short | None = None


class Certification(Dated):
    name: Short
    issuer: Short | None = None
    issued: PartialDate | None = None
    expires: PartialDate | None = None
    credential_id: Short | None = None
    credential_url: Short | None = None
    status: Literal["completed", "planned", "in_progress", "expired", "unknown"] = "unknown"


class Skill(Strict):
    name: Short
    category: Short | None = None
    proficiency: Short | None = None
    years: float | None = Field(None, ge=0, le=100)
    last_used: PartialDate | None = None
    supporting_records: list[Short] = Field(default_factory=list, max_length=50)


class Project(DetailedRole):
    start: PartialDate | None = None
    end: PartialDate | None = None
    current: bool = False
    name: Short
    organization: Short | None = None
    role: Short | None = None
    description: Long | None = None
    responsibilities: Long | None = None
    outcomes: Long | None = None
    metrics: Long | None = None
    skills: list[Short] = Field(default_factory=list, max_length=50)
    evidence: Long | None = None


class Language(Dated):
    name: Short
    code: (
        Annotated[str, Field(pattern=r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$", max_length=24)] | None
    ) = None
    level: Level = "unknown"
    certification: Short | None = None
    issuer: Short | None = None
    examined: PartialDate | None = None
    expires: PartialDate | None = None
    score: Short | None = None
    evidence: Long | None = None
    description: Short | None = None


class Authorization(Strict):
    country: Short
    status: Literal["authorized", "restricted", "sponsorship", "pending", "unknown"]
    restrictions: Long | None = None
    sponsorship_required: bool | None = None
    expires: PartialDate | None = None
    explanation: Long | None = None


class Screening(Strict):
    category: Short
    answer_type: Literal["boolean", "number", "date", "currency", "text", "choice", "unknown"]
    answer: Long | float | bool | None = None
    contexts: list[Short] = Field(default_factory=list, max_length=50)
    instructions: Long | None = None

    @model_validator(mode="after")
    def check_answer(self):
        from datetime import date

        if self.answer_type == "unknown":
            valid = self.answer is None
        elif self.answer_type == "boolean":
            valid = type(self.answer) is bool
        elif self.answer_type in {"number", "currency"}:
            valid = type(self.answer) is float
        else:
            valid = isinstance(self.answer, str)
            if valid and self.answer_type == "date":
                date.fromisoformat(self.answer)
        if not valid:
            raise ValueError("Answer does not match the selected type")
        return self


FACTS = {
    "personal": Personal,
    "employment": Employment,
    "education": Education,
    "certifications": Certification,
    "skills": Skill,
    "projects": Project,
    "achievements": Project,
    "languages": Language,
    "work-authorization": Authorization,
    "screening-answers": Screening,
}
PROFESSIONAL = set(FACTS) - {"languages", "work-authorization", "screening-answers"}


class Rule(Strict):
    field: Short
    value: Short
    policy: Literal["mandatory", "preferred", "excluded", "unspecified"]


class Jobs(Strict):
    alternative_roles: list[Short] = Field(default_factory=list, max_length=50)
    seniority: list[Short] = Field(default_factory=list, max_length=20)
    countries: list[Short] = Field(default_factory=list, max_length=50)
    language_preferences: list[Short] = Field(default_factory=list, max_length=50)
    employer_types: list[Short] = Field(default_factory=list, max_length=50)
    employer_sizes: list[Short] = Field(default_factory=list, max_length=50)
    open_to_all_industries: bool = True
    career_transition: Long | None = None
    remote_restrictions: Long | None = None
    roles: list[Short] = Field(default_factory=list, max_length=50)
    industries: list[Short] = Field(default_factory=list, max_length=50)
    locations: list[Short] = Field(default_factory=list, max_length=50)
    employment_types: list[Short] = Field(default_factory=list, max_length=30)
    arrangements: list[Short] = Field(default_factory=list, max_length=30)
    employers: list[Short] = Field(default_factory=list, max_length=50)
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] | None = None
    minimum_salary: float | None = Field(None, ge=0, le=1e9)
    preferred_salary: float | None = Field(None, ge=0, le=1e9)
    salary_period: Literal["hour", "month", "year"] = "year"
    salary_basis: Literal["gross", "net"] = "gross"
    unknown_salary: Decision = "review"
    relocate: bool = False
    commute_km: int | None = Field(None, ge=0, le=10000)
    max_posting_age_hours: int | None = Field(None, ge=1, le=8760)
    unknown_filter: Decision = "review"
    rules: list[Rule] = Field(default_factory=list, max_length=100)


class Instructions(Strict):
    text: str = Field("", max_length=12000)
    document_instructions: Long | None = None
    application_instructions: Long | None = None


class Weights(Strict):
    experience: int = Field(30, ge=0, le=100)
    skills: int = Field(30, ge=0, le=100)
    education: int = Field(10, ge=0, le=100)
    industry: int = Field(10, ge=0, le=100)
    responsibilities: int = Field(20, ge=0, le=100)

    @model_validator(mode="after")
    def total(self):
        if sum(self.model_dump().values()) != 100:
            raise ValueError("Professional weights must sum to 100")
        return self


class Threshold(Strict):
    minimum: int | None = Field(None, ge=0, le=100)


class LanguageInterpretation(Strict):
    description: Short
    level: Level = "unknown"
    mandatory: bool | None = None
    uncertain: bool = True


class LanguagePolicy(Strict):
    ambiguous: Literal["review", "fail", "unknown"] = "review"
    missing_evidence: Literal["review", "fail", "unknown"] = "review"
    descriptions: list[LanguageInterpretation] = Field(default_factory=list, max_length=50)


class Documents(Strict):
    cv_level: Literal["disabled", "conservative", "moderate", "advanced"] = "conservative"
    allowed_changes: list[
        Literal[
            "summary",
            "ordering",
            "responsibility_wording",
            "formatting",
            "skills_order",
            "achievement_order",
            "layout",
            "supported_terminology",
        ]
    ] = Field(default_factory=list, max_length=8)
    cover_letter: Literal["disabled", "always", "mandatory_only", "when_accepted", "manual"] = (
        "disabled"
    )
    language: Short | None = None
    tone: Literal["formal", "professional", "direct", "conversational"] = "professional"
    writing_style: Long | None = None
    cover_letter_length: Short | None = None
    cv_length: Short | None = None
    cover_letter_motivation: Long | None = None
    cover_letter_template: Long | None = None
    research_employer: bool = False
    ats_friendly: bool = True
    require_cv_review: bool = True
    require_letter_review: bool = True
    ai_consent: bool = False
    attest_original_cv: bool = False
    cv_template: Literal["classic", "compact"] = "classic"
    letter_template: Literal["classic", "compact"] = "classic"
    letter_language: Short | None = None
    formats: list[Literal["pdf", "docx"]] = Field(
        default_factory=lambda: ["pdf", "docx"], min_length=1, max_length=2
    )
    include_contact: bool = True
    include_portfolio: bool = False
    include_languages: bool = True
    include_work_authorization: bool = False
    semantic_validation: bool = False
    preparation_mode: Literal["manual", "automatic", "automatic_above_score"] = "manual"
    preparation_minimum_score: int = Field(95, ge=0, le=100)
    max_packages_per_day: int = Field(100, ge=1, le=500)
    max_repair_attempts: int = Field(1, ge=0, le=2)
    max_batch: int = Field(5, ge=1, le=20)
    max_ai_calls: int = Field(15, ge=1, le=60)


ClockTime = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class Automation(Strict):
    enabled: bool = False
    mode: Literal["discovery", "assisted", "supervised", "autonomous"] = "supervised"
    schedule: Literal["manual", "interval", "daily"] = "manual"
    timezone: Short | None = None
    applications_per_day: int | None = Field(None, ge=0, le=1000)
    applications_per_execution: int | None = Field(None, ge=0, le=1000)
    frequency_minutes: int | None = Field(None, ge=15, le=43200)
    active_from: ClockTime | None = None
    active_until: ClockTime | None = None
    browser_concurrency: int = Field(1, ge=1, le=8)
    browser_timeout_minutes: int = Field(10, ge=1, le=120)
    retries: int = Field(0, ge=0, le=3)
    email_interval_minutes: int | None = Field(None, ge=5, le=1440)
    notifications: bool = False
    daily_report: bool = False
    automatic_submission_threshold: int | None = Field(None, ge=0, le=100)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value):
        if value is not None:
            try:
                ZoneInfo(value)
            except (ValueError, ZoneInfoNotFoundError):
                raise ValueError("Use an IANA timezone") from None
        return value


class Source(Strict):
    identifier: Short
    name: Short
    url: Short | None = None
    enabled: bool = False
    region: Short | None = None
    priority: int = Field(0, ge=0, le=100)
    integration: Literal["manual_link", "alert", "api", "feed", "career_portal"] = "manual_link"
    requires_authentication: bool = False
    policy_notes: Long | None = None
    query: Short | None = None


class Sources(Strict):
    entries: list[Source] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def unique_identifiers(self):
        if len({item.identifier.casefold() for item in self.entries}) != len(self.entries):
            raise ValueError("Source identifiers must be unique")
        return self


class Provider(Strict):
    name: Short = "OpenAI"
    kind: Literal["openai", "openai-compatible"] = "openai"
    base_url: str = Field("https://api.openai.com/v1", max_length=500)
    enabled: bool = False
    default_model: Short | None = None
    fallback_model: Short | None = None


class ProviderUpdate(Provider):
    api_key: SecretStr | None = Field(None, min_length=1, max_length=4096)


Task = Literal[
    "cv-parsing",
    "document-classification",
    "document-evidence",
    "preference-interpretation",
    "job-requirements",
    "professional-assessment",
    "language-requirements",
    "cv-personalization",
    "cover-letter",
    "document-validation",
    "screening",
    "browser",
    "email",
    "recruitment",
    "qa-analysis",
]


class Route(Strict):
    primary: Short | None = None
    fallback: Short | None = None
    max_output_tokens: int = Field(2000, ge=64, le=12000)
    timeout_seconds: int = Field(45, ge=5, le=90)


class Routing(Strict):
    routes: dict[Task, Route] = Field(default_factory=dict)


class Price(Strict):
    input_per_million: float = Field(ge=0, le=1000)
    output_per_million: float = Field(ge=0, le=1000)
    cached_per_million: float | None = Field(None, ge=0, le=1000)


class Budget(Strict):
    global_daily_requests: int | None = Field(None, ge=0, le=1_000_000)
    candidate_daily_requests: int | None = Field(None, ge=0, le=100_000)
    candidate_daily_usd: float | None = Field(None, ge=0, le=1e6)
    candidate_monthly_usd: float | None = Field(None, ge=0, le=1e6)
    task_daily_usd: dict[Task, Annotated[float, Field(ge=0, le=1e6)]] = Field(default_factory=dict)
    daily_usd: float | None = Field(None, ge=0, le=1e6)
    monthly_usd: float | None = Field(None, ge=0, le=1e6)
    token_limit: int | None = Field(None, ge=1, le=1000000)
    pricing: dict[Short, Price] = Field(default_factory=dict, max_length=100)


class Onboarding(Strict):
    step: int = Field(1, ge=1, le=10)
    confirmed: bool = False


class AdaptiveBrowser(Strict):
    default_profile_id: UUID | None = None
    browser_enabled: bool = True
    headed: bool = True
    takeover_enabled: bool = True
    intervention_timeout_seconds: int = Field(600, ge=30, le=600)
    idle_timeout_seconds: int = Field(600, ge=30, le=600)
    model_mode: Literal["disabled", "controlled", "configured"] = "controlled"
    max_steps: int = Field(2, ge=1, le=4)
    timeout_seconds: int = Field(35, ge=8, le=35)
    max_workflow_usd: float | None = Field(None, gt=0, le=100)
    max_daily_usd: float | None = Field(None, gt=0, le=1000)
    max_monthly_usd: float | None = Field(None, gt=0, le=30000)
    max_session_seconds: int = Field(600, ge=60, le=600)


DOMAINS = {
    "jobs": Jobs,
    "instructions": Instructions,
    "professional-scoring": Weights,
    "professional-threshold": Threshold,
    "language-policy": LanguagePolicy,
    "documents": Documents,
    "automation": Automation,
    "sources": Sources,
    "ai-provider": Provider,
    "ai-routing": Routing,
    "adaptive-browser": AdaptiveBrowser,
    "ai-budgets": Budget,
    "onboarding": Onboarding,
}
