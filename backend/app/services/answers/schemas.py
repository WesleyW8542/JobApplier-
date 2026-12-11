import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints


class AnswerCategory(StrEnum):
    about_me = "about_me"
    motivation = "motivation"
    experience = "experience"
    behavioral = "behavioral"
    technical = "technical"
    logistics = "logistics"
    other = "other"


def _blank_to_none(v: object) -> object:
    return None if isinstance(v, str) and not v.strip() else v


Company = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None,
    BeforeValidator(_blank_to_none),
]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]


class AnswerIn(BaseModel):
    question: Question
    category: AnswerCategory = AnswerCategory.other
    company: Company = None  # set => only reused for this company
    answer: Text


class AnswerUpdate(BaseModel):
    question: Question | None = None
    category: AnswerCategory | None = None
    company: Company = None
    clear_company: bool = False  # explicit, so an omitted field never widens reuse
    answer: Text | None = None


class AnswerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str
    category: AnswerCategory
    company: str | None
    answer: str
    version: int
    created_at: datetime
    updated_at: datetime


class AnswerVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    answer: str
    created_at: datetime


class AnswerDetail(AnswerOut):
    versions: list[AnswerVersionOut] = Field(default_factory=list)


class AnswerSuggestion(AnswerOut):
    score: float
