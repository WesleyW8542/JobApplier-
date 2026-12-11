"""SQLAlchemy models. Import everything here so Alembic sees all tables."""

from app.models.ai import AIProviderConfig, AISettings, AIUsageEvent, ProviderSwitchEvent
from app.models.application import Application, ApplicationEvent
from app.models.automation import AutomationSettings, TaskRun, WorkerHeartbeat
from app.models.base import Base
from app.models.clarification import Clarification
from app.models.credential import CareerAccount, CredentialAudit, VaultKey
from app.models.document import Document
from app.models.email import EmailConnection, EmailOAuthState
from app.models.jobs import Job, JobPreferences, JobSource, JobSourceRef
from app.models.knowledge import Answer, AnswerVersion, KnowledgeChunk, KnowledgeFile
from app.models.matching import JobMatch
from app.models.portal import PortalSession
from app.models.profile import CandidateProfile, Education, Experience, Project
from app.models.recruitment import RecruitmentMessage
from app.models.report import NotificationSettings, Report
from app.models.user import User, UserSession

__all__ = [
    "AutomationSettings",
    "TaskRun",
    "WorkerHeartbeat",
    "AIProviderConfig",
    "AISettings",
    "AIUsageEvent",
    "ProviderSwitchEvent",
    "PortalSession",
    "Answer",
    "AnswerVersion",
    "Application",
    "ApplicationEvent",
    "Base",
    "CandidateProfile",
    "Clarification",
    "CareerAccount",
    "CredentialAudit",
    "VaultKey",
    "Document",
    "Education",
    "EmailConnection",
    "EmailOAuthState",
    "Experience",
    "Job",
    "JobMatch",
    "JobPreferences",
    "JobSource",
    "JobSourceRef",
    "KnowledgeChunk",
    "KnowledgeFile",
    "NotificationSettings",
    "Project",
    "RecruitmentMessage",
    "Report",
    "User",
    "UserSession",
]
