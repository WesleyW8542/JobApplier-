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

from app.services.discovery.internships import InternshipTrack


class PostedDateConfidence(StrEnum):
    VERIFIED = "verified"  # the source states the posting date explicitly
    INFERRED = "inferred"  # derived (e.g. "posted 3 days ago")
    UNKNOWN = "unknown"  # never claim recency from discovered_at alone


class EmploymentType(StrEnum):
    INTERNSHIP = "internship"
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    TEMPORARY = "temporary"


class NormalizedJob(BaseModel):
    source: str
    board: str  # the board/list it was found on (Greenhouse token, Lever site, ...)
    source_job_id: str
    company: str
    title: str
    location: str | None = None
    remote: bool | None = None
    employment_type: EmploymentType | None = None
    internship_track: InternshipTrack | None = None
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
    # Company spaces are dropped so a board slug ("examplecorp") matches "Example Corp".
    c = _normalize(_COMPANY_SUFFIXES.sub("", company.lower())).replace(" ", "")
    t = _normalize(_TITLE_NOISE.sub("", title))
    loc = _normalize(location or "")
    return hashlib.sha256(f"{c}|{t}|{loc}".encode()).hexdigest()[:32]


class BoardResult(BaseModel):
    company_name: str | None  # display label for the board, when the source provides one
    jobs: list[NormalizedJob]


class JobSourceAdapter(ABC):
    """One source type. Adapters only call documented public endpoints on fixed hosts:
    the user supplies a board identifier, never a URL, so there is nothing to redirect."""

    kind: str

    @abstractmethod
    async def fetch_board(self, identifier: str) -> BoardResult:
        """Every currently listed posting on the board. Missing postings count as closed."""
