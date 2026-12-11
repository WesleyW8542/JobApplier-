import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.services.answers.schemas import AnswerCategory, Question, Text


class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    sensitive: bool = False


class ApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Text
    category: AnswerCategory = AnswerCategory.other
    company_specific: bool = True


class Citation(BaseModel):
    label: str
    quote: str


class ClarificationOut(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    company: str
    title: str
    question: str
    sensitive: bool
    status: Literal["pending", "approved", "skipped"]
    reason: Literal[
        "review",
        "sensitive",
        "credential",
        "insufficient_evidence",
        "provider_setup",
        "provider_unavailable",
        "grounded",
        "drafted_for_review",
        "salary",
    ]
    suggestion: str | None
    citations: list[Citation]
    approved_answer: str | None
    answer_id: uuid.UUID | None
    created_at: datetime
