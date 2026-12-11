"""Lever Postings API (public, documented, no auth).

GET https://api.lever.co/v0/postings/{site}?mode=json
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
    from_epoch,
    guess_employment_type,
    html_to_text,
    looks_remote,
)

API = "https://api.lever.co/v0/postings"


def _salary(raw: dict) -> str | None:
    if raw.get("salaryDescriptionPlain"):
        return clean(raw["salaryDescriptionPlain"], 300)
    rng = raw.get("salaryRange")
    if not isinstance(rng, dict):
        return None
    low, high = rng.get("min"), rng.get("max")
    if isinstance(low, int | float) and isinstance(high, int | float):
        interval = str(rng.get("interval", "")).replace("-", " ")
        text = f"{rng.get('currency', '')} {low:,} to {high:,} {interval}"
        return clean(text, 300)
    return None


class LeverAdapter(JobSourceAdapter):
    kind = "lever"

    def __init__(self, transport=None) -> None:
        self.transport = transport

    async def fetch_board(self, identifier: str) -> BoardResult:
        data = await fetch_json(f"{API}/{identifier}?mode=json", transport=self.transport)
        if not isinstance(data, list):
            raise SourceError("Unexpected response from Lever.")
        now = datetime.now(UTC)
        jobs = []
        for raw in data:
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("hostedUrl"):
                continue
            cats = raw.get("categories") or {}
            title = clean(raw.get("text"), 300) or "Untitled role"
            location = clean(cats.get("location"), 500)
            created = from_epoch(raw.get("createdAt"), millis=True)
            parts = [raw.get("descriptionPlain") or ""]
            for section in raw.get("lists") or []:
                if isinstance(section, dict):
                    body = html_to_text(section.get("content"))
                    parts.append(f"{section.get('text', '')}\n{body}")
            parts.append(raw.get("additionalPlain") or "")
            workplace = str(raw.get("workplaceType") or "")
            jobs.append(
                NormalizedJob(
                    source=self.kind,
                    board=identifier,
                    source_job_id=str(raw["id"]),
                    company=identifier,
                    title=title,
                    location=location,
                    remote=True if workplace == "remote" else looks_remote(location),
                    employment_type=guess_employment_type(cats.get("commitment"), title),
                    description="\n\n".join(p.strip() for p in parts if p and p.strip())[:50_000],
                    application_url=raw.get("applyUrl") or raw["hostedUrl"],
                    posted_at=created,
                    posted_date_confidence=(
                        PostedDateConfidence.VERIFIED if created else PostedDateConfidence.UNKNOWN
                    ),
                    discovered_at=now,
                    salary_text=_salary(raw),
                )
            )
        # Lever's postings API doesn't return the company's display name.
        return BoardResult(company_name=None, jobs=jobs)
