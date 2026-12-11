"""Recognise the application systems JobApplier can fill, from a job's application URL.

Only exact, well-known hosts count. Tracking parameters and fragments are dropped, and the
apply URL is rebuilt from validated path segments, so a posting can't steer the browser to
another host or path.
"""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

ATS_KINDS = ("greenhouse", "lever", "ashby", "workday")
ATS_LABELS = {
    "greenhouse": "Greenhouse",
    "lever": "Lever",
    "ashby": "Ashby",
    "workday": "Workday",
}

_SEGMENT = re.compile(r"^[A-Za-z0-9._~-]{1,200}$")
_GREENHOUSE_HOSTS = {
    "boards.greenhouse.io": "job-boards.greenhouse.io",
    "job-boards.greenhouse.io": "job-boards.greenhouse.io",
    "boards.eu.greenhouse.io": "job-boards.eu.greenhouse.io",
    "job-boards.eu.greenhouse.io": "job-boards.eu.greenhouse.io",
}
_LEVER_HOSTS = {"jobs.lever.co", "jobs.eu.lever.co"}
_WORKDAY_HOST = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}\.wd[0-9]{1,3}\.myworkdayjobs\.com$")
_GREENHOUSE_ID = re.compile(r"^[0-9]{1,20}$")


@dataclass(frozen=True)
class Target:
    kind: str  # greenhouse | lever | ashby | workday
    host: str
    apply_url: str
    company: str  # board name, or the Workday tenant

    @property
    def label(self) -> str:
        return ATS_LABELS[self.kind]


def _segments(path: str) -> list[str] | None:
    parts = [p for p in path.split("/") if p]
    return parts if all(_SEGMENT.fullmatch(p) for p in parts) else None


def detect(url: str | None) -> Target | None:
    """The application system behind ``url``, or None when JobApplier can't fill it."""
    if not url or len(url) > 2000:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme not in {"http", "https"} or parts.port or parts.username or parts.password:
        return None
    segments = _segments(parts.path)
    if segments is None:
        return None

    if host in _GREENHOUSE_HOSTS:
        canonical = _GREENHOUSE_HOSTS[host]
        if segments[:1] == ["embed"] and segments[1:2] in (["job_app"], ["job_board"]):
            query = parse_qs(parts.query)
            board = (query.get("for") or [""])[0]
            job = (query.get("token") or [""])[0]
            segments = [board, "jobs", job] if board and job else []
        if len(segments) >= 3 and segments[1] == "jobs" and _GREENHOUSE_ID.fullmatch(segments[2]):
            board = segments[0].lower()
            if _SEGMENT.fullmatch(board):
                return Target(
                    "greenhouse", canonical, f"https://{canonical}/{board}/jobs/{segments[2]}", board
                )
        return None

    if host in _LEVER_HOSTS:
        if len(segments) >= 2 and segments[2:] in ([], ["apply"]):
            company, posting = segments[0], segments[1]
            return Target("lever", host, f"https://{host}/{company}/{posting}/apply", company)
        return None

    if host == "jobs.ashbyhq.com":
        if len(segments) >= 2 and segments[2:] in ([], ["application"]):
            org, posting = segments[0], segments[1]
            return Target(
                "ashby", host, f"https://{host}/{org}/{posting}/application", org
            )
        return None

    if _WORKDAY_HOST.fullmatch(host):
        if "job" in segments:
            index = segments.index("job")
            # Path: [locale]/site/job/location/title_id[/apply/...]
            if 1 <= index <= 2 and len(segments) >= index + 2:
                end = segments.index("apply") if "apply" in segments[index:] else len(segments)
                path = "/".join(segments[:end])
                return Target("workday", host, f"https://{host}/{path}", host.split(".", 1)[0])
        return None
    return None
