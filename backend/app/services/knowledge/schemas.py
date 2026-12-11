import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class KnowledgeFileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    path: str
    created_at: datetime
    updated_at: datetime


class KnowledgeFileDetail(KnowledgeFileOut):
    content: str


class KnowledgeFileCreate(BaseModel):
    path: str = Field(min_length=1, max_length=255)
    content: str = ""  # length is checked by the service so the message is friendly


class KnowledgeFileUpdate(BaseModel):
    path: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = None


class ImportOut(BaseModel):
    created: list[str]
    skipped: list[str]
    rejected: list[str]


class TemplatesOut(BaseModel):
    created: list[str]


class SearchHit(BaseModel):
    chunk_id: uuid.UUID
    file_id: uuid.UUID
    file_path: str
    heading: str
    snippet: str
    score: float
