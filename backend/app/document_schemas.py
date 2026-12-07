from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.candidate_schemas import Short, Strict

Kind = Literal["cv", "letter"]
FileFormat = Literal["pdf", "docx"]
LetterRequirement = Literal["unknown", "required", "optional", "not_requested"]


class Claim(Strict):
    evidence_id: Short
    text: Annotated[str, Field(min_length=1, max_length=600)]


class Selection(Strict):
    claims: list[Claim] = Field(min_length=1, max_length=24)


class DocumentPreparation(Strict):
    job_ids: list[UUID] = Field(default_factory=list, max_length=20)
    letter_requirement: LetterRequirement = "unknown"
    include_letter: bool | None = None
    regenerate: Kind | None = None


class DocumentEdit(Strict):
    claims: list[Claim] = Field(min_length=1, max_length=24)
    motivation: Annotated[str, Field(max_length=1400)] | None = None


class Approval(Strict):
    note: str = Field("", max_length=1000)


class WritingStyle(Strict):
    professional_context: str = Field("", max_length=2000)
    preferred_phrases: str = Field("", max_length=1000)
    phrases_to_avoid: str = Field("", max_length=1000)


class SemanticIssue(Strict):
    evidence_id: Short
    severity: Literal["critical", "major", "minor"]
    explanation: Short


class SemanticValidation(Strict):
    issues: list[SemanticIssue] = Field(max_length=24)
