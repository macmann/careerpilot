"""Document library contracts and conservative supporting-fact scopes."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.candidate_schemas import PartialDate, Short, Strict

Category = Literal[
    "certification",
    "degree",
    "transcript",
    "employment_reference",
    "arbeitszeugnis",
    "language",
    "training",
    "portfolio",
    "cover_letter",
    "other",
]
EVIDENCE_SECTIONS = {
    "certification": {"certifications", "skills"},
    "degree": {"education", "achievements"},
    "transcript": {"education", "achievements"},
    "employment_reference": {"employment", "skills", "projects", "achievements"},
    "arbeitszeugnis": {"employment", "skills", "projects", "achievements"},
    "language": {"languages"},
    "training": {"certifications", "skills", "education"},
    "portfolio": {"projects", "skills", "achievements"},
    "cover_letter": set(),
    "other": set(),
}


class Metadata(Strict):
    category: Category = "other"
    title: str = Field(min_length=1, max_length=255)
    issuer: Short | None = None
    issue_date: PartialDate | None = None
    expiration_date: PartialDate | None = None
    language: Short | None = None
    notes: str = Field("", max_length=4000)


class Processing(Strict):
    use_ai: bool = False
    consent: bool = False
    force: bool = False


class Classification(Strict):
    category: Category
    title: Short | None = None
    issuer: Short | None = None
    issue_date: PartialDate | None = None
    expiration_date: PartialDate | None = None
    language: Short | None = None
    writing_preferences: str | None = Field(None, max_length=1600)
    uncertainty: str = Field("", max_length=600)


class Proposal(Strict):
    section: Literal[
        "employment",
        "education",
        "certifications",
        "skills",
        "projects",
        "achievements",
        "languages",
    ]
    value: dict
    page: int = Field(ge=1, le=100)
    excerpt: str = Field(min_length=8, max_length=1200)
    uncertainty: str = Field("", max_length=600)


class Proposals(Strict):
    facts: list[Proposal] = Field(default_factory=list, max_length=20)


class Review(Strict):
    decision: Literal["accept", "reject", "defer", "link"]
    value: dict | None = None
    fact_id: UUID | None = None
    acknowledge_conflict: bool = False
