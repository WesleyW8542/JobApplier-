"""Ashby public job posting API (documented, no auth).

GET https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true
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
    looks_remote,
    parse_iso,
)

API = "https://api.ashbyhq.com/posting-api/job-board"


class AshbyAdapter(JobSourceAdapter):
    kind = "ashby"

    def __init__(self, transport=None) -> None:
        self.transport = transport

    async def fetch_board(self, identifier: str) -> BoardResult:
        data = await fetch_json(
            f"{API}/{identifier}?includeCompensation=true", transport=self.transport
        )
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise SourceError("Unexpected response from Ashby.")
        now = datetime.now(UTC)
        jobs = []
        for raw in data["jobs"]:
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("jobUrl"):
                continue
            if raw.get("isListed") is False:
                continue
            title = clean(raw.get("title"), 300) or "Untitled role"
            location = clean(raw.get("location"), 500)
            published = parse_iso(raw.get("publishedAt"))
            comp = raw.get("compensation") if isinstance(raw.get("compensation"), dict) else {}
            remote = (raw.get("workplaceType") == "Remote") or None
            jobs.append(
                NormalizedJob(
                    source=self.kind,
                    board=identifier,
                    source_job_id=str(raw["id"]),
                    company=identifier,
                    title=title,
                    location=location,
                    remote=remote if remote else looks_remote(location),
                    employment_type=guess_employment_type(raw.get("employmentType"), title),
                    description=(raw.get("descriptionPlain") or "")[:50_000],
                    application_url=raw.get("applyUrl") or raw["jobUrl"],
                    posted_at=published,
                    posted_date_confidence=(
                        PostedDateConfidence.VERIFIED if published else PostedDateConfidence.UNKNOWN
                    ),
                    discovered_at=now,
                    salary_text=clean(
                        comp.get("scrapeableCompensationSalarySummary")
                        or comp.get("compensationTierSummary"),
                        300,
                    ),
                )
            )
        return BoardResult(company_name=None, jobs=jobs)
