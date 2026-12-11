"""SQLAlchemy models. Import everything here so Alembic sees all tables."""

from app.models.ai import AIProviderConfig, AISettings, AIUsageEvent, ProviderSwitchEvent
from app.models.base import Base
from app.models.document import Document
from app.models.knowledge import Answer, AnswerVersion, KnowledgeChunk, KnowledgeFile
from app.models.profile import CandidateProfile, Education, Experience, Project
from app.models.user import User, UserSession

__all__ = [
    "AIProviderConfig",
    "AISettings",
    "AIUsageEvent",
    "ProviderSwitchEvent",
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
