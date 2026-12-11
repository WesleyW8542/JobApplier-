"""Internship Radar's public JSON, restricted to records sourced from an employer."""

import hashlib
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.services.discovery.base import (
    BoardResult,
    EmploymentType,
    JobSourceAdapter,
    NormalizedJob,
    PostedDateConfidence,
)
from app.services.discovery.internships import tracker_category
from app.services.discovery.sources.common import SourceError, clean, fetch_json, parse_iso

RAW = "https://raw.githubusercontent.com/IS-tib/internship-radar/main/listings.json"


class InternshipRadarAdapter(JobSourceAdapter):
    kind = "radar"

    def __init__(self, transport=None) -> None:
        self.transport = transport

    async def fetch_board(self, identifier: str) -> BoardResult:
        data = await fetch_json(RAW, transport=self.transport, max_bytes=25 * 1024 * 1024)
        if not isinstance(data, dict) or not isinstance(data.get("listings"), list):
            raise SourceError("Unexpected Internship Radar feed format.")
        now = datetime.now(UTC)
        jobs = []
        for raw in data["listings"]:
            if (
                not isinstance(raw, dict)
                or raw.get("is_first_party") is not True
                or raw.get("level") != "intern"
                or raw.get("status") != "open"
            ):
                continue
            url, identity = raw.get("url"), raw.get("identity")
            company, title = clean(raw.get("company"), 200), clean(raw.get("title"), 300)
            if (
                not company
                or not title
                or not isinstance(url, str)
                or not isinstance(identity, str)
            ):
                continue
            remote = raw.get("remote")
            stamp = raw.get("posted")
            posted = parse_iso(stamp.get("value")) if isinstance(stamp, dict) else None
            try:
                parts = urlsplit(url)
                if (
                    parts.scheme != "https"
                    or not parts.hostname
                    or parts.username
                    or parts.password
                ):
                    continue
                jobs.append(
                    NormalizedJob(
                        source=self.kind,
                        board=identifier,
                        source_job_id=hashlib.sha256(identity.encode()).hexdigest(),
                        company=company,
                        title=title,
                        location=clean(raw.get("location_display"), 500),
                        remote=remote if isinstance(remote, bool) else None,
                        employment_type=EmploymentType.INTERNSHIP,
                        internship_track=tracker_category(raw.get("category")),
                        application_url=url,
                        posted_at=posted,
                        posted_date_confidence=(
                            PostedDateConfidence.INFERRED
                            if posted
                            else PostedDateConfidence.UNKNOWN
                        ),
                        discovered_at=now,
                    )
                )
            except ValueError:
                continue
        return BoardResult(company_name="Internship Radar", jobs=jobs)
