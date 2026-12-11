"""SQLAlchemy models. Import everything here so Alembic sees all tables."""

from app.models.base import Base
from app.models.document import Document
from app.models.knowledge import Answer, AnswerVersion, KnowledgeChunk, KnowledgeFile
from app.models.profile import CandidateProfile, Education, Experience, Project
from app.models.user import User, UserSession

__all__ = [
    "Answer",
    "AnswerVersion",
    "Base",
    "CandidateProfile",
    "Document",
    "Education",
    "Experience",
    "KnowledgeChunk",
    "KnowledgeFile",
    "Project",
    "User",
    "UserSession",
]
