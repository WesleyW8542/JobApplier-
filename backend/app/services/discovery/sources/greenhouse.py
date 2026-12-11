"""Greenhouse Job Board API (public, documented, no auth).

GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true
"""

from datetime import UTC, datetime, timedelta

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
DETAIL_LIMIT = 20


class GreenhouseAdapter(JobSourceAdapter):
    kind = "greenhouse"

    def __init__(self, transport=None) -> None:
        self.transport = transport

    async def fetch_board(self, identifier: str) -> BoardResult:
        data = await fetch_json(f"{API}/{identifier}/jobs?content=true", transport=self.transport)
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise SourceError("Unexpected response from Greenhouse.")
        now = datetime.now(UTC)
        observed_dates = await self._recent_publication_dates(identifier, data["jobs"], now)
        jobs, company = [], None
        for raw in data["jobs"]:
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("absolute_url"):
                continue
            company = company or clean(raw.get("company_name"), 200)
            title = clean(raw.get("title"), 300) or "Untitled role"
            location = clean((raw.get("location") or {}).get("name"), 500)
            # first_published is the real posting date; updated_at changes on any edit.
            published = parse_iso(raw.get("first_published")) or observed_dates.get(str(raw["id"]))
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

    async def _recent_publication_dates(
        self, identifier: str, jobs: list, now: datetime
    ) -> dict[str, datetime]:
        """Use edit dates to prioritize a bounded set of public detail lookups."""
        cutoff = now - timedelta(hours=24)
        candidates: dict[str, datetime] = {}
        for job in jobs:
            if not isinstance(job, dict) or parse_iso(job.get("first_published")):
                continue
            job_id = str(job.get("id"))
            updated = parse_iso(job.get("updated_at"))
            if (
                job_id.isascii()
                and job_id.isdecimal()
                and len(job_id) <= 20
                and updated is not None
                and cutoff <= updated <= now
            ):
                candidates[job_id] = updated
        published = {}
        for job_id in sorted(candidates, key=candidates.__getitem__, reverse=True)[:DETAIL_LIMIT]:
            try:
                detail = await fetch_json(
                    f"{API}/{identifier}/jobs/{job_id}",
                    transport=self.transport,
                    max_bytes=1_000_000,
                    timeout=5,
                )
            except SourceError:
                # Keep the board results and stop enrichment, including on rate limits.
                break
            if isinstance(detail, dict) and str(detail.get("id")) == job_id:
                if date := parse_iso(detail.get("first_published")):
                    published[job_id] = date
        return published
