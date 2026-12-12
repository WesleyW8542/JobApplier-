"""Recognise the application systems JobApplier can fill, from a job's application URL.

Only exact, well-known hosts count. Tracking parameters and fragments are dropped, and the
apply URL is rebuilt from validated path segments, so a posting can't steer the browser to
another host or path.
"""

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, parse_qsl, urlsplit

ATS_KINDS = ("greenhouse", "lever", "ashby", "workday", "site")
ATS_LABELS = {
    "greenhouse": "Greenhouse",
    "lever": "Lever",
    "ashby": "Ashby",
    "workday": "Workday",
    "site": "Employer site",
}
# Systems whose forms JobApplier knows exactly. Autonomous mode sends only these on its own;
# everything else (including Workday) waits for the user's Submit.
AUTONOMOUS_KINDS = frozenset({"greenhouse", "lever", "ashby"})
# Job boards and aggregators: applying there isn't applying on the employer's site.
_AGGREGATORS = (
    "jobright.ai", "linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com",
    "joinhandshake.com", "simplify.jobs", "wellfound.com", "builtin.com", "dice.com",
    "monster.com", "careerbuilder.com", "google.com", "levels.fyi", "intern-list.com",
    "github.com", "notion.site", "lensa.com", "talent.com", "adzuna.com", "jooble.org",
)
_HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_SECOND_LEVEL = {"co", "com", "ac", "org", "net", "gov", "edu"}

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
_KNOWN_SUFFIXES = (".greenhouse.io", ".lever.co", ".ashbyhq.com", "greenhouse.io", "lever.co",
                   "ashbyhq.com")


@dataclass(frozen=True)
class Target:
    kind: str  # greenhouse | lever | ashby | workday
    host: str
    apply_url: str
    company: str  # board name, or the Workday tenant

    @property
    def label(self) -> str:
        return ATS_LABELS[self.kind]


def site_of(host: str) -> str:
    """The registrable part of ``host`` (careers.example.co.uk -> example.co.uk), used to
    keep an employer-site run on that employer's own domain."""
    labels = host.lower().rstrip(".").split(".")
    keep = 3 if len(labels) >= 3 and labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2 else 2
    return ".".join(labels[-keep:])


def detect_site(url: str | None) -> Target | None:
    """Any other public employer page, filled with the general reader. Job aggregators,
    IP addresses and non-public names are refused; so is anything ``detect`` recognises."""
    if not url or len(url) > 2000 or detect(url) is not None:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme not in {"http", "https"} or parts.port or parts.username or parts.password:
        return None
    if not _HOST.fullmatch(host) or host.endswith((".local", ".internal", ".localhost")):
        return None
    if any(host == a or host.endswith("." + a) for a in _AGGREGATORS):
        return None
    if _WORKDAY_HOST.fullmatch(host) or host.endswith(_KNOWN_SUFFIXES):
        return None  # a known system's URL that ``detect`` couldn't place: don't guess
    path = parts.path or "/"
    query = f"?{parts.query}" if parts.query else ""
    return Target("site", host, f"https://{host}{path}{query}", site_of(host))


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
                url = f"https://{canonical}/{board}/jobs/{segments[2]}"
                return Target("greenhouse", canonical, url, board)
        return None

    if host in _LEVER_HOSTS:
        if len(segments) >= 2 and segments[2:] in ([], ["apply"]):
            company, posting = segments[0], segments[1]
            return Target("lever", host, f"https://{host}/{company}/{posting}/apply", company)
        return None

    if host == "jobs.ashbyhq.com":
        if len(segments) >= 2 and segments[2:] in ([], ["application"]):
            org, posting = segments[0], segments[1]
            return Target("ashby", host, f"https://{host}/{org}/{posting}/application", org)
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


# Query parameters that name the posting on employer sites (?gh_jid=123, ?jobId=...).
_ID_PARAMS = frozenset(
    {"gh_jid", "jobid", "job_id", "id", "jid", "reqid", "req_id", "requisitionid", "postingid"}
)
MAX_KEY = 300


def posting_key(url: str | None) -> str | None:
    """A posting's identity across job lists: the system, the company's board and the
    posting or requisition id. Two job rows with the same key are one application.
    Workday keys on the requisition id, so a role listed under several locations counts once."""
    target = detect(url)
    if target is not None:
        parts = [p for p in urlsplit(target.apply_url).path.split("/") if p]
        if target.kind == "greenhouse":
            ident = parts[2]
        elif target.kind in {"lever", "ashby"}:
            ident = parts[1]
        else:  # workday: .../job/<location>/<Title_R12345>
            ident = parts[-1].rsplit("_", 1)[-1]
        return f"{target.kind}:{target.company}:{ident}".lower()[:MAX_KEY]
    if not url or len(url) > 2000:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".").removeprefix("www.")
    if parts.scheme not in {"http", "https"} or not host:
        return None
    ids = sorted(
        (k.lower(), v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() in _ID_PARAMS
    )
    query = "?" + "&".join(f"{k}={v}" for k, v in ids) if ids else ""
    key = f"url:{host}{parts.path.rstrip('/').lower()}{query}"
    if len(key) > MAX_KEY:
        key = "url:" + hashlib.sha256(key.encode()).hexdigest()
    return key
