"""Jobright's public job lists on GitHub (e.g. jobright-ai/2026-Software-Engineer-Internship).

Each repository's README is a Markdown table:
| Company | Job Title | Location | Work Model | Date Posted |
The identifier is only the repository name, so the host and owner are fixed. We read the
README only; we never fetch jobright.ai itself. Table text is untrusted: only https links
to jobright.ai job pages are kept, and every cell is cleaned and length-limited.
"""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from app.services.discovery.base import (
    BoardResult,
    EmploymentType,
    JobSourceAdapter,
    NormalizedJob,
    PostedDateConfidence,
)
from app.services.discovery.sources.common import (
    SourceError,
    clean,
    fetch_text,
    guess_employment_type,
)

RAW = "https://raw.githubusercontent.com/jobright-ai/{repo}/HEAD/README.md"
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 3000
MAX_AGE = timedelta(days=120)
JOB_HOSTS = {"jobright.ai", "www.jobright.ai"}

_CELL_SPLIT = re.compile(r"(?<!\\)\|")
_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
_JOB_ID = re.compile(r"^/jobs/info/([A-Za-z0-9]{6,64})/?$")
_MONTHS = {
    m: i
    for i, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
        start=1,
    )
}
_WORK_MODEL = {"remote": True, "on site": False, "onsite": False, "hybrid": False}


def _text(cell: str) -> str:
    """Visible text of a Markdown cell: link labels kept, emphasis and escapes dropped."""
    value = _LINK.sub(lambda m: m.group(1), cell)
    value = value.replace("**", "").replace("__", "").replace("\\|", "|")
    return " ".join(value.split()).strip()


def _job_link(cell: str) -> tuple[str, str] | None:
    """(job id, clean https URL) of the jobright.ai job page linked in the title cell."""
    for _, url in _LINK.findall(cell):
        parts = urlsplit(url)
        if parts.scheme != "https" or (parts.hostname or "").lower() not in JOB_HOSTS:
            continue
        match = _JOB_ID.match(parts.path)
        if match:
            # Tracking parameters are dropped; the job page needs only its id.
            return match.group(1), f"https://jobright.ai/jobs/info/{match.group(1)}"
    return None


def posted_date(value: str, now: datetime) -> datetime | None:
    """'Dec 11' has no year: take the latest such date that isn't in the future."""
    parts = value.replace(",", " ").split()
    if len(parts) < 2 or parts[0][:3].lower() not in _MONTHS or not parts[1].isdigit():
        return None
    month, day = _MONTHS[parts[0][:3].lower()], int(parts[1])
    for year in (now.year, now.year - 1):
        try:
            candidate = datetime(year, month, day, tzinfo=UTC)
        except ValueError:
            return None
        if candidate <= now + timedelta(days=1):
            return candidate
    return None


class JobrightAdapter(JobSourceAdapter):
    kind = "jobright"

    def __init__(self, transport=None) -> None:
        self.transport = transport

    async def fetch_board(self, identifier: str) -> BoardResult:
        readme = await fetch_text(
            RAW.format(repo=identifier), transport=self.transport, max_bytes=MAX_BYTES
        )
        now = datetime.now(UTC)
        internship_list = "intern" in identifier.lower()
        columns: dict[str, int] | None = None  # header of the table being read
        found_table = False
        company = None
        jobs: list[NormalizedJob] = []
        seen: set[str] = set()
        for line in readme.splitlines():
            line = line.strip()
            if not line.startswith("|"):
                columns = None  # any other line ends a Markdown table
                continue
            cells = [c.strip() for c in _CELL_SPLIT.split(line.strip("|"))]
            if columns is None:
                names = [_text(c).lower() for c in cells]
                if "company" in names and "job title" in names:
                    columns = {name: i for i, name in enumerate(names)}
                    found_table = True
                continue
            if set("".join(cells)) <= set("-: "):
                continue  # the |---|---| separator row

            def cell(name: str, cells=cells, columns=columns) -> str:
                i = columns.get(name)
                return cells[i] if i is not None and i < len(cells) else ""

            name = _text(cell("company"))
            if name and name != "↳":
                company = name
            link = _job_link(cell("job title"))
            title = clean(_text(cell("job title")), 300)
            if not (link and title and company) or link[0] in seen:
                continue
            posted = posted_date(_text(cell("date posted")), now)
            if posted is None or now - posted > MAX_AGE:
                continue
            seen.add(link[0])
            location = clean(_text(cell("location")), 500)
            remote = _WORK_MODEL.get(_text(cell("work model")).lower())
            jobs.append(
                NormalizedJob(
                    source=self.kind,
                    board=identifier,
                    source_job_id=link[0],
                    company=clean(company, 200) or "Unknown company",
                    title=title,
                    location=location,
                    remote=remote,
                    employment_type=(
                        EmploymentType.INTERNSHIP
                        if internship_list
                        else guess_employment_type(None, title)
                    ),
                    description="",
                    application_url=link[1],
                    posted_at=posted,
                    # The list gives month and day only; the year is inferred.
                    posted_date_confidence=PostedDateConfidence.INFERRED,
                    discovered_at=now,
                )
            )
            if len(jobs) >= MAX_ROWS:
                break
        if not found_table:
            raise SourceError("Unexpected format in the Jobright list.")
        return BoardResult(company_name="Jobright list", jobs=jobs)
