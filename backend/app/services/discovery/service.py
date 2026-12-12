"""Job discovery: the boards a user follows, fetching them, and querying the shared jobs table.

Jobs are public postings stored once (deduplicated by fingerprint). A user sees a job only
when one of its source refs belongs to a board the user follows, so following and
unfollowing boards never touches another user's view.
"""

import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.models.jobs import Job, JobPreferences, JobSource, JobSourceRef
from app.models.matching import JobMatch
from app.services.discovery import places
from app.services.discovery.base import JobSourceAdapter, NormalizedJob
from app.services.discovery.internships import TITLE_PATTERNS, InternshipTrack
from app.services.discovery.schemas import PreferencesIO, SourceKind
from app.services.discovery.sources.ashby import AshbyAdapter
from app.services.discovery.sources.common import SourceError
from app.services.discovery.sources.greenhouse import GreenhouseAdapter
from app.services.discovery.sources.jobright import JobrightAdapter
from app.services.discovery.sources.lever import LeverAdapter
from app.services.discovery.sources.radar import InternshipRadarAdapter
from app.services.discovery.sources.simplify import SimplifyAdapter

log = logging.getLogger(__name__)

MAX_SOURCES_PER_USER = 50
COOLDOWN = timedelta(minutes=10)
_CHUNK = 1000

ADAPTERS: dict[str, type[JobSourceAdapter]] = {
    "greenhouse": GreenhouseAdapter,
    "lever": LeverAdapter,
    "ashby": AshbyAdapter,
    "simplify": SimplifyAdapter,
    "jobright": JobrightAdapter,
    "radar": InternshipRadarAdapter,
}

# Board names are path segments on a fixed host: no slashes, no query, can't start with a dot.
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{2,59}$")
_HOSTS = {
    "greenhouse": {"boards.greenhouse.io", "job-boards.greenhouse.io"},
    "lever": {"jobs.lever.co"},
    "ashby": {"jobs.ashbyhq.com"},
    "simplify": {"github.com"},
    "jobright": {"github.com"},
    "radar": {"github.com"},
}
# GitHub-hosted lists: the owner is fixed, the user picks only the repository.
_GITHUB_OWNERS = {"simplify": "simplifyjobs", "jobright": "jobright-ai", "radar": "is-tib"}
_EXAMPLES = {
    "greenhouse": "https://job-boards.greenhouse.io/examplecorp",
    "lever": "https://jobs.lever.co/examplecorp",
    "ashby": "https://jobs.ashbyhq.com/examplecorp",
    "simplify": "https://github.com/SimplifyJobs/Summer2027-Internships",
    "jobright": "https://github.com/jobright-ai/2026-Software-Engineer-Internship",
    "radar": "https://github.com/IS-tib/internship-radar",
}


class DiscoveryError(Exception):
    """Message is safe to show to the user."""


def parse_identifier(kind: SourceKind | str, raw: str) -> str:
    """Board name from a board URL or a bare name. Only known hosts are accepted."""
    kind = str(kind)
    value = raw.strip()
    bad = DiscoveryError(f"That doesn't look like a {kind} board. Example: {_EXAMPLES[kind]}")
    if "://" in value or value.startswith(tuple(_HOSTS[kind])):
        parts = urlsplit(value if "://" in value else f"https://{value}")
        host = (parts.hostname or "").lower()
        if parts.scheme not in {"http", "https"} or host not in _HOSTS[kind]:
            raise bad
        segments = [s for s in parts.path.split("/") if s]
        if kind == "greenhouse" and segments[:2] == ["embed", "job_board"]:
            segments = parse_qs(parts.query).get("for", [])[:1]
        if kind in _GITHUB_OWNERS:
            if len(segments) < 2 or segments[0].lower() != _GITHUB_OWNERS[kind]:
                raise bad
            segments = segments[1:]
        if not segments:
            raise bad
        value = segments[0]
    if kind == "radar":
        if value.lower() != "internship-radar":
            raise bad
        return "internship-radar"
    if kind in _GITHUB_OWNERS:
        if not _REPO.fullmatch(value):
            raise bad
        return value
    if not _SLUG.fullmatch(value):
        raise bad
    # Greenhouse and Lever board names are lowercase; Ashby's are matched as given.
    return value.lower() if kind in {"greenhouse", "lever"} else value


# ---- sources -------------------------------------------------------------------------------


def list_sources(db: Session, user_id: uuid.UUID) -> list[JobSource]:
    return list(
        db.scalars(
            select(JobSource).where(JobSource.user_id == user_id).order_by(JobSource.created_at)
        )
    )


def get_source(db: Session, user_id: uuid.UUID, source_id: uuid.UUID) -> JobSource | None:
    return db.scalar(
        select(JobSource).where(JobSource.id == source_id, JobSource.user_id == user_id)
    )


def add_source(db: Session, user_id: uuid.UUID, kind: SourceKind, raw: str) -> JobSource:
    identifier = parse_identifier(kind, raw)
    existing = db.scalars(select(JobSource).where(JobSource.user_id == user_id)).all()
    if any(s.kind == kind.value and s.identifier == identifier for s in existing):
        raise DiscoveryError("You already follow that board.")
    if len(existing) >= MAX_SOURCES_PER_USER:
        raise DiscoveryError(f"You can follow at most {MAX_SOURCES_PER_USER} boards.")
    source = JobSource(user_id=user_id, kind=kind.value, identifier=identifier)
    db.add(source)
    db.commit()
    return source


def set_enabled(db: Session, source: JobSource, enabled: bool) -> JobSource:
    source.enabled = enabled
    db.commit()
    return source


def delete_source(db: Session, source: JobSource) -> None:
    # Jobs stay: they are shared public data and other users may follow the same board.
    db.delete(source)
    db.commit()


# ---- fetching ------------------------------------------------------------------------------


@dataclass
class FetchOutcome:
    fetched: bool
    message: str
    new_jobs: int = 0
    closed_jobs: int = 0


def _active_count(db: Session, kind: str, board: str) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(JobSourceRef)
            .where(JobSourceRef.source == kind, JobSourceRef.board == board, JobSourceRef.active)
        )
        or 0
    )


def _recent_board_fetch(db: Session, kind: str, board: str, now: datetime) -> JobSource | None:
    """Any user's latest check of this public board within the cooldown. Boards are public, so
    reusing it saves the job board from duplicate requests."""
    return db.scalar(
        select(JobSource)
        .where(
            JobSource.kind == kind,
            JobSource.identifier == board,
            JobSource.last_fetched_at > now - COOLDOWN,
        )
        .order_by(JobSource.last_fetched_at.desc())
        .limit(1)
    )


def due_sources(db: Session, user_id: uuid.UUID, *, limit: int = 3) -> list[JobSource]:
    return list(
        db.scalars(
            select(JobSource)
            .where(
                JobSource.user_id == user_id,
                JobSource.enabled.is_(True),
                or_(
                    JobSource.last_fetched_at.is_(None),
                    JobSource.last_fetched_at <= datetime.now(UTC) - COOLDOWN,
                ),
            )
            .order_by(JobSource.last_fetched_at.asc().nulls_first(), JobSource.id)
            .limit(limit)
        )
    )


async def fetch_source(
    db: Session, source: JobSource, *, transport: httpx.AsyncBaseTransport | None = None
) -> FetchOutcome:
    now = datetime.now(UTC)
    digest = hashlib.sha256(f"job-board:{source.kind}:{source.identifier}".encode()).digest()
    lock_id = int.from_bytes(digest[:8], byteorder="big", signed=True)
    if not db.scalar(select(func.pg_try_advisory_xact_lock(lock_id))):
        return FetchOutcome(False, "A board check is already running.")
    recent = _recent_board_fetch(db, source.kind, source.identifier, now)
    if recent is not None:
        source.label = source.label or recent.label
        source.last_status, source.last_error = recent.last_status, recent.last_error
        source.last_fetched_at = recent.last_fetched_at
        source.job_count = _active_count(db, source.kind, source.identifier)
        db.commit()
        return FetchOutcome(
            False, source.last_error or "Checked in the last few minutes; showing saved results."
        )

    adapter = ADAPTERS[source.kind](transport=transport)
    try:
        board = await adapter.fetch_board(source.identifier)
    except SourceError as exc:
        source.last_fetched_at, source.last_status = now, "error"
        source.last_error = str(exc)[:300]
        db.commit()
        log.info("job source fetch failed kind=%s board=%s", source.kind, source.identifier)
        return FetchOutcome(True, str(exc))

    new_jobs, closed = upsert_board(db, source.kind, source.identifier, board.jobs, now)
    if board.company_name:
        source.label = board.company_name[:200]
    source.last_fetched_at, source.last_status, source.last_error = now, "ok", None
    source.job_count = _active_count(db, source.kind, source.identifier)
    db.commit()
    log.info(
        "job source fetched kind=%s board=%s jobs=%d new=%d closed=%d",
        source.kind,
        source.identifier,
        len(board.jobs),
        new_jobs,
        closed,
    )
    return FetchOutcome(True, f"Found {len(board.jobs)} open postings.", new_jobs, closed)


def _chunks(items: list, size: int = _CHUNK):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _fill(job: Job, nj: NormalizedJob, now: datetime) -> None:
    """Refresh a job from a source. Only fills gaps or upgrades, so two sources describing
    the same posting can't flip its fields back and forth. Fingerprint fields stay fixed."""
    if nj.description and len(nj.description) > len(job.description or ""):
        job.description = nj.description
    if nj.posted_at and (job.posted_at is None or job.posted_date_confidence != "verified"):
        job.posted_at = nj.posted_at
        job.posted_date_confidence = nj.posted_date_confidence.value
    job.remote = job.remote or nj.remote
    job.employment_type = job.employment_type or (
        nj.employment_type.value if nj.employment_type else None
    )
    if nj.internship_track and not job.internship_track:
        job.internship_track = nj.internship_track.value
    if nj.source in {"greenhouse", "ashby", "lever"}:
        job.application_url = str(nj.application_url)[:2000]
    job.deadline = nj.deadline or job.deadline
    job.salary_text = nj.salary_text or job.salary_text
    job.last_seen_at = now
    if job.status != "open":
        job.status, job.closed_at = "open", None


def upsert_board(
    db: Session, kind: str, board: str, jobs: list[NormalizedJob], now: datetime
) -> tuple[int, int]:
    """Store one board's current postings. Returns (new jobs, jobs closed)."""
    refs = {
        r.source_job_id: r
        for r in db.scalars(
            select(JobSourceRef).where(JobSourceRef.source == kind, JobSourceRef.board == board)
        )
    }
    unique = list({nj.source_job_id: nj for nj in jobs}.values())

    known_ids = [refs[nj.source_job_id].job_id for nj in unique if nj.source_job_id in refs]
    by_id: dict[uuid.UUID, Job] = {}
    for chunk in _chunks(known_ids):
        by_id.update({j.id: j for j in db.scalars(select(Job).where(Job.id.in_(chunk)))})
    fps = list({nj.fingerprint() for nj in unique if nj.source_job_id not in refs})
    by_fp: dict[str, Job] = {}
    for chunk in _chunks(fps):
        by_fp.update(
            {j.fingerprint: j for j in db.scalars(select(Job).where(Job.fingerprint.in_(chunk)))}
        )

    new_jobs = 0
    for nj in unique:
        url = str(nj.application_url)[:2000]
        ref = refs.get(nj.source_job_id)
        job = by_id.get(ref.job_id) if ref else None
        if job is None:
            fp = nj.fingerprint()
            job = by_fp.get(fp)
            if job is None:
                job = Job(
                    id=uuid.uuid4(),
                    fingerprint=fp,
                    company=nj.company[:200],
                    title=nj.title[:300],
                    location=nj.location,
                    application_url=url,
                    description="",
                    posted_date_confidence="unknown",
                    status="open",
                    first_seen_at=now,
                )
                db.add(job)
                by_fp[fp] = job
                new_jobs += 1
            if ref is None:
                ref = JobSourceRef(
                    job_id=job.id, source=kind, board=board, source_job_id=nj.source_job_id, url=url
                )
                db.add(ref)
                refs[nj.source_job_id] = ref
            else:
                ref.job_id = job.id
        _fill(job, nj, now)
        ref.url, ref.active, ref.last_seen_at = url, True, now

    seen = {nj.source_job_id for nj in unique}
    gone = [r for sid, r in refs.items() if sid not in seen and r.active]
    for r in gone:
        r.active = False
    db.flush()

    closed = 0
    gone_job_ids = list({r.job_id for r in gone})
    for chunk in _chunks(gone_job_ids):
        still_listed = exists().where(JobSourceRef.job_id == Job.id, JobSourceRef.active)
        for job in db.scalars(
            select(Job).where(Job.id.in_(chunk), Job.status == "open", ~still_listed)
        ):
            job.status, job.closed_at = "closed", now
            closed += 1
    return new_jobs, closed


# ---- querying ------------------------------------------------------------------------------


def visible_to(user_id: uuid.UUID):
    """A job is visible to a user only through an enabled board they follow."""
    return exists().where(
        JobSourceRef.job_id == Job.id,
        JobSource.user_id == user_id,
        JobSource.enabled,
        JobSource.kind == JobSourceRef.source,
        JobSource.identifier == JobSourceRef.board,
    )


def _place_clause(term: str):
    """A US state matches its name or code as whole words; anything else is a substring."""
    patterns = places.state_patterns(term)
    if patterns is None:
        return Job.location.ilike(_like(term), escape="\\")
    return or_(*[Job.location.op("~*")(p) for p in patterns])


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@dataclass
class JobFilters:
    q: str | None = None
    days: int | None = None
    remote: bool = False
    employment_type: str | None = None
    verified_only: bool = False
    include_closed: bool = False
    internship_track: InternshipTrack | None = None
    first_seen_days: int | None = None
    matches_preferences: bool = False
    recommended: bool = False  # score >= min_score and not ineligible
    saved_only: bool = False
    include_dismissed: bool = False
    sort: str = "recent"  # recent | score
    limit: int = 50
    offset: int = 0


def keyword_clause(prefs: JobPreferences):
    """Titles containing any of the user's keywords, or None when they set none."""
    if not prefs.keywords:
        return None
    return or_(*[Job.title.ilike(_like(k), escape="\\") for k in prefs.keywords])


def preference_clauses(prefs: JobPreferences, now: datetime, *, keywords: bool = True) -> list:
    clauses = []
    if keywords and prefs.keywords:
        clauses.append(keyword_clause(prefs))
    for k in prefs.exclude_keywords:
        clauses.append(~Job.title.ilike(_like(k), escape="\\"))
    if prefs.locations:
        place = or_(*[_place_clause(loc) for loc in prefs.locations])
        clauses.append(or_(place, Job.remote.is_(True)) if prefs.remote_ok else place)
    elif not prefs.remote_ok:
        clauses.append(Job.remote.is_not(True))
    if prefs.employment_types:
        clauses.append(Job.employment_type.in_(prefs.employment_types))
    # Unknown posting dates stay visible (labelled as unknown) rather than silently hidden.
    clauses.append(
        or_(Job.posted_at.is_(None), Job.posted_at >= now - timedelta(days=prefs.max_age_days))
    )
    return clauses


def list_jobs(
    db: Session, user_id: uuid.UUID, f: JobFilters
) -> tuple[list[tuple[Job, JobMatch | None]], int]:
    now = datetime.now(UTC)
    clauses = [visible_to(user_id)]
    if not f.include_closed:
        clauses.append(Job.status == "open")
    if f.q:
        pattern = _like(f.q)
        clauses.append(
            or_(
                Job.title.ilike(pattern, escape="\\"),
                Job.company.ilike(pattern, escape="\\"),
                Job.location.ilike(pattern, escape="\\"),
            )
        )
    if f.days:
        clauses.append(Job.posted_at.between(now - timedelta(days=f.days), now))
    if f.remote:
        clauses.append(Job.remote.is_(True))
    if f.employment_type:
        clauses.append(Job.employment_type == f.employment_type)
    if f.verified_only:
        clauses.append(Job.posted_date_confidence == "verified")
    if f.first_seen_days:
        clauses.append(Job.first_seen_at.between(now - timedelta(days=f.first_seen_days), now))
    if f.internship_track is not None:
        clauses.append(Job.employment_type == "internship")
        if f.internship_track != InternshipTrack.all:
            pattern = TITLE_PATTERNS[f.internship_track]
            clauses.append(
                or_(
                    Job.internship_track == f.internship_track.value,
                    Job.title.op("~*")(pattern),
                )
            )
    prefs = get_preferences(db, user_id)
    if f.matches_preferences and prefs is not None:
        clauses.extend(preference_clauses(prefs, now))
    if f.recommended:
        clauses.append(JobMatch.score >= (prefs.min_score if prefs else 60))
        clauses.append(JobMatch.eligibility_status != "ineligible")
    if f.saved_only:
        clauses.append(JobMatch.state == "saved")
    elif not f.include_dismissed:
        clauses.append(or_(JobMatch.state.is_(None), JobMatch.state != "dismissed"))
    where = and_(*clauses)
    # Matches are per user: the join condition carries the user id.
    joined = select(Job, JobMatch).outerjoin(
        JobMatch, and_(JobMatch.job_id == Job.id, JobMatch.user_id == user_id)
    )
    total = db.scalar(select(func.count()).select_from(joined.where(where).subquery())) or 0
    recent = (Job.posted_at.desc().nulls_last(), Job.first_seen_at.desc(), Job.id)
    if f.first_seen_days:
        recent = (Job.first_seen_at.desc(), Job.id)
    order = (JobMatch.score.desc().nulls_last(), *recent) if f.sort == "score" else recent
    rows = db.execute(joined.where(where).order_by(*order).limit(f.limit).offset(f.offset))
    return [(job, match) for job, match in rows], total


def get_job(db: Session, user_id: uuid.UUID, job_id: uuid.UUID) -> Job | None:
    return db.scalar(select(Job).where(Job.id == job_id, visible_to(user_id)))


def job_refs(db: Session, user_id: uuid.UUID, job: Job) -> list[JobSourceRef]:
    """Only the refs from boards this user follows."""
    return list(
        db.scalars(
            select(JobSourceRef)
            .join(
                JobSource,
                and_(
                    JobSource.kind == JobSourceRef.source,
                    JobSource.identifier == JobSourceRef.board,
                    JobSource.user_id == user_id,
                ),
            )
            .where(JobSourceRef.job_id == job.id)
            .order_by(JobSourceRef.source)
        )
    )


# ---- preferences ---------------------------------------------------------------------------


def get_preferences(db: Session, user_id: uuid.UUID) -> JobPreferences | None:
    return db.scalar(select(JobPreferences).where(JobPreferences.user_id == user_id))


def update_preferences(db: Session, user_id: uuid.UUID, data: PreferencesIO) -> JobPreferences:
    prefs = get_preferences(db, user_id) or JobPreferences(user_id=user_id)
    prefs.keywords = list(dict.fromkeys(data.keywords))
    prefs.exclude_keywords = list(dict.fromkeys(data.exclude_keywords))
    prefs.locations = list(dict.fromkeys(data.locations))
    prefs.remote_ok = data.remote_ok
    prefs.employment_types = [t.value for t in dict.fromkeys(data.employment_types)]
    prefs.max_age_days = data.max_age_days
    prefs.min_score = data.min_score
    prefs.countries = list(dict.fromkeys(data.countries))
    prefs.target_seasons = list(dict.fromkeys(data.target_seasons))
    prefs.interests = list(dict.fromkeys(data.interests))
    prefs.internships_only = data.internships_only
    prefs.max_experience_years = data.max_experience_years
    prefs.apply_min_score = data.apply_min_score
    prefs.review_min_score = min(data.review_min_score, data.apply_min_score)
    prefs.apply_within_days = data.apply_within_days
    db.add(prefs)
    db.commit()
    return prefs
