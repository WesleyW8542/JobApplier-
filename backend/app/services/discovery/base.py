"""Job source contract and normalized job record.

Each source (Greenhouse, Lever, Ashby, GitHub internship lists, ...) is an adapter
that returns ``NormalizedJob`` records. Deduplication works on ``fingerprint()``,
so the same posting found through two sources collapses to one job.
"""

import hashlib
import re
import unicodedata
from abc import ABC, abstractmethod
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, HttpUrl


class PostedDateConfidence(StrEnum):
    VERIFIED = "verified"  # the source states the posting date explicitly
    INFERRED = "inferred"  # derived (e.g. "posted 3 days ago")
    UNKNOWN = "unknown"  # never claim recency from discovered_at alone


class NormalizedJob(BaseModel):
    source: str
    source_job_id: str
    company: str
    title: str
    location: str | None = None
    employment_type: str | None = None
    description: str = ""
    application_url: HttpUrl
    posted_at: datetime | None = None
    posted_date_confidence: PostedDateConfidence = PostedDateConfidence.UNKNOWN
    discovered_at: datetime
    deadline: datetime | None = None
    salary_text: str | None = None
    required_qualifications: list[str] = Field(default_factory=list)
    preferred_qualifications: list[str] = Field(default_factory=list)

    def fingerprint(self) -> str:
        return job_fingerprint(self.company, self.title, self.location)


_COMPANY_SUFFIXES = re.compile(r"\b(inc|llc|ltd|corp|corporation|co|company|plc|gmbh)\b\.?")
_TITLE_NOISE = re.compile(r"[\(\[].*?[\)\]]")  # "(Summer 2027)", "[Remote]"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def job_fingerprint(company: str, title: str, location: str | None) -> str:
    """Stable cross-source identity for a posting.

    Strips legal suffixes and bracketed qualifiers so "Acme, Inc." /
    "Software Engineer Intern (Summer 2027)" matches "ACME" / "Software Engineer Intern".
    """
    c = _normalize(_COMPANY_SUFFIXES.sub("", company.lower()))
    t = _normalize(_TITLE_NOISE.sub("", title))
    loc = _normalize(location or "")
    return hashlib.sha256(f"{c}|{t}|{loc}".encode()).hexdigest()[:32]


class JobQuery(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    max_age_hours: int | None = 24


class JobSourceAdapter(ABC):
    name: str

    @abstractmethod
    async def fetch_jobs(self, query: JobQuery) -> list[NormalizedJob]:
        """Fetch postings through a permitted public API or feed only."""
