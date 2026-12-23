from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.candidate_schemas import Level, Short, Strict

Evidence = Annotated[str, Field(min_length=8, max_length=1600)]
Necessity = Literal["mandatory", "preferred", "optional", "alternative", "unclear"]
Interpretation = Literal["explicit", "inferred", "ambiguous", "unknown"]
ProfessionalCategory = Literal["experience", "skills", "responsibilities", "education", "industry"]
CEFR = Literal["A1", "A2", "B1", "B2", "C1", "C2"]


class Requirement(Strict):
    description: Short
    evidence: Evidence
    necessity: Necessity
    interpretation: Interpretation = "explicit"
    group: Short | None = None
    condition: Short | None = None
    confidence: float | None = Field(None, ge=0, le=1)


class ProfessionalRequirement(Requirement):
    category: ProfessionalCategory
    competency: Short | None = None
    importance: Literal["essential", "important", "desirable", "optional", "context"] | None = None
    minimum_years: float | None = Field(None, ge=0, le=80)


class AdditionalRequirement(Requirement):
    category: Literal[
        "authorization",
        "license",
        "certification",
        "education",
        "location",
        "employment_type",
        "salary",
        "other",
    ]
    value: Short | None = None
    sponsorship_available: bool | None = None
    salary_min: float | None = Field(None, ge=0)
    salary_max: float | None = Field(None, ge=0)
    currency: Short | None = None
    period: Short | None = None


class JobRequirements(Strict):
    professional: list[ProfessionalRequirement] = Field(max_length=45)
    additional: list[AdditionalRequirement] = Field(max_length=25)


class LanguageRequirement(Requirement):
    language: Short
    code: Annotated[str, Field(pattern=r"^[a-z]{2,3}$")] | None = None
    level: Level | None = None
    lower: CEFR | None = None
    upper: CEFR | None = None

    @model_validator(mode="after")
    def consistent_range(self):
        levels = ("A1", "A2", "B1", "B2", "C1", "C2")
        if self.lower and self.upper and levels.index(self.lower) > levels.index(self.upper):
            raise ValueError("Invalid language range")
        return self


class LanguageRequirements(Strict):
    requirements: list[LanguageRequirement] = Field(max_length=25)


class Match(Strict):
    requirement_id: Short
    status: Literal["matched", "partial", "transferable", "unmet", "insufficient"]
    candidate_ids: list[UUID] = Field(default_factory=list, max_length=10)
    explanation: Annotated[str, Field(min_length=1, max_length=650)]


class CategoryScore(Strict):
    category: ProfessionalCategory
    score: int = Field(ge=0, le=100)
    explanation: Annotated[str, Field(min_length=1, max_length=650)]


class ProfessionalOutput(Strict):
    categories: list[CategoryScore] = Field(max_length=5)
    matches: list[Match] = Field(max_length=45)


class AssessmentSettings(Strict):
    consent: bool = False
    automatic: bool = False
    batch_size: int = Field(5, ge=1, le=20)
    ai_calls_per_run: int = Field(15, ge=1, le=60)
    declared_no_languages: bool = False

    @model_validator(mode="after")
    def permission(self):
        if self.automatic and not self.consent:
            raise ValueError("Consent is required for automatic AI assessment")
        return self


class AssessmentRequest(Strict):
    job_ids: list[UUID] = Field(default_factory=list, max_length=20)
    mode: Literal["assess", "reassess", "recalculate"] = "assess"
    search: str = Field("", max_length=100)


class ReviewResolution(Strict):
    action: Literal["resolved", "skip"]
    note: Annotated[str, Field(min_length=1, max_length=1000)]
    languages: LanguageRequirements | None = None
