"""SimplifyJobs internship lists on GitHub (public, community-maintained).

The machine-readable file lives at
https://raw.githubusercontent.com/SimplifyJobs/{repo}/dev/.github/scripts/listings.json
The identifier is only the repository name (e.g. "Summer2027-Internships"), so the host and
owner are fixed.
"""

from datetime import UTC, datetime, timedelta

from app.services.discovery.base import (
    BoardResult,
    EmploymentType,
    JobSourceAdapter,
    NormalizedJob,
    PostedDateConfidence,
)
from app.services.discovery.internships import tracker_category
from app.services.discovery.sources.common import SourceError, clean, fetch_json, from_epoch

RAW = "https://raw.githubusercontent.com/SimplifyJobs/{repo}/dev/.github/scripts/listings.json"
MAX_BYTES = 40 * 1024 * 1024  # the list is large (~14 MB in late 2026)
MAX_AGE = timedelta(days=120)  # older listings are almost always filled


class SimplifyAdapter(JobSourceAdapter):
    kind = "simplify"

    def __init__(self, transport=None) -> None:
        self.transport = transport

    async def fetch_board(self, identifier: str) -> BoardResult:
        data = await fetch_json(
            RAW.format(repo=identifier), transport=self.transport, max_bytes=MAX_BYTES, timeout=60
        )
        if not isinstance(data, list):
            raise SourceError("Unexpected format in the internship list.")
        now = datetime.now(UTC)
        jobs = []
        for raw in data:
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("url"):
                continue
            if not raw.get("active") or raw.get("is_visible") is False:
                continue
            posted = from_epoch(raw.get("date_posted"))
            if posted is None or now - posted > MAX_AGE:
                continue
            url = str(raw["url"])
            if not url.startswith(("https://", "http://")):
                continue
            locations = [str(x) for x in raw.get("locations") or [] if x]
            location = clean("; ".join(locations), 500)
            jobs.append(
                NormalizedJob(
                    source=self.kind,
                    board=identifier,
                    source_job_id=str(raw["id"])[:200],
                    company=clean(raw.get("company_name"), 200) or "Unknown company",
                    title=clean(raw.get("title"), 300) or "Untitled role",
                    location=location,
                    remote=True if location and "remote" in location.lower() else None,
                    employment_type=EmploymentType.INTERNSHIP,
                    internship_track=tracker_category(raw.get("category")),
                    description="",
                    application_url=url,
                    posted_at=posted,
                    # The tracker date has not been verified against the employer board.
                    posted_date_confidence=PostedDateConfidence.INFERRED,
                    discovered_at=now,
                )
            )
        return BoardResult(company_name="Simplify internship list", jobs=jobs)
