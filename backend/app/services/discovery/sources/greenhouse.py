"""Greenhouse Job Board API (public, documented, no auth).

GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true
"""

from datetime import UTC, datetime

from app.services.discovery.base import (
    BoardResult,
    JobSourceAdapter,
    NormalizedJob,
    PostedDateConfidence,
)
from app.services.discovery.sources.common import (
    SourceError,
    clean,
    fetch_json,
    guess_employment_type,
    html_to_text,
    looks_remote,
    parse_iso,
)

API = "https://boards-api.greenhouse.io/v1/boards"


class GreenhouseAdapter(JobSourceAdapter):
    kind = "greenhouse"

    def __init__(self, transport=None) -> None:
        self.transport = transport

    async def fetch_board(self, identifier: str) -> BoardResult:
        data = await fetch_json(f"{API}/{identifier}/jobs?content=true", transport=self.transport)
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise SourceError("Unexpected response from Greenhouse.")
        now = datetime.now(UTC)
        jobs, company = [], None
        for raw in data["jobs"]:
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("absolute_url"):
                continue
            company = company or clean(raw.get("company_name"), 200)
            title = clean(raw.get("title"), 300) or "Untitled role"
            location = clean((raw.get("location") or {}).get("name"), 500)
            # first_published is the real posting date; updated_at changes on any edit.
            published = parse_iso(raw.get("first_published"))
            posted, confidence = (
                (published, PostedDateConfidence.VERIFIED)
                if published
                else (None, PostedDateConfidence.UNKNOWN)
            )
            jobs.append(
                NormalizedJob(
                    source=self.kind,
                    board=identifier,
                    source_job_id=str(raw["id"]),
                    company=company or identifier,
                    title=title,
                    location=location,
                    remote=looks_remote(location, title),
                    employment_type=guess_employment_type(None, title),
                    description=html_to_text(raw.get("content"), escaped=True),
                    application_url=raw["absolute_url"],
                    posted_at=posted,
                    posted_date_confidence=confidence,
                    discovered_at=now,
                    deadline=parse_iso(raw.get("application_deadline")),
                )
            )
        return BoardResult(company_name=company, jobs=jobs)
