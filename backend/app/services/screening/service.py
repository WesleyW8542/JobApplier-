"""One screening pass per automation check (M19).

1. Shortlist cheaply in SQL: open, recent, not dismissed or already ineligible, a
   technical-looking title (and an internship title when the user wants only those).
2. Fetch the full posting for a bounded batch (``SCREEN_BATCH``) from the employer's job
   system; sites that rate-limit are left alone and retried hours later.
3. Re-run eligibility on the full text: mandatory requirements now reject (PhD-only,
   graduation window, experience, major, season, country, closed).
4. Score relevance 0–100 for every eligible role in the window and file it into a band
   (apply / review / skip) using the user's thresholds.

Only step 2 touches the network, and no step calls an AI: borderline roles are re-scored
by AI separately, in small batches (``automation.tasks.judge_relevance``).
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.jobs import Job, JobPreferences
from app.models.matching import JobMatch
from app.services.discovery import service as discovery
from app.services.matching import service as matching
from app.services.screening import score as scoring
from app.services.screening.postings import Fetcher

logger = logging.getLogger(__name__)

SCREEN_BATCH = 25
RETRY_AFTER = timedelta(hours=6)
# Titles worth fetching: anything that could be a technical role. Postgres regex.
TECH_TITLE = (
    r"(engineer|develop|software|programm|\mswe\M|\msde\M|machine learning|\mml\M|\mai\M|"
    r"data|comput|technolog|technical|research|scien|platform|back.?end|front.?end|"
    r"full.?stack|mobile|\mios\M|android|cloud|security|infrastructure|devops|\mweb\M|"
    r"automation|robotics|\mit\M)"
)
INTERNSHIP = r"\m(intern|interns|internship|co-?op)\M"


def window(prefs: JobPreferences | None, now: datetime) -> list:
    """Postings automation may apply to: open, not reported closed, recently posted."""
    days = prefs.apply_within_days if prefs is not None else 14
    clauses = [
        Job.status == "open",
        or_(Job.description_status.is_(None), Job.description_status != "closed"),
        Job.posted_date_confidence == "verified",
        Job.posted_at.between(now - timedelta(days=days), now),
    ]
    if prefs is not None and prefs.internships_only:
        clauses.append(
            or_(
                Job.title.op("~*", is_comparison=True)(INTERNSHIP),
                Job.employment_type == "internship",
                Job.internship_track.is_not(None),
            )
        )
    return clauses


def _base(user_id: uuid.UUID, prefs: JobPreferences | None, now: datetime):
    return (
        select(JobMatch, Job)
        .join(Job, Job.id == JobMatch.job_id)
        .where(
            JobMatch.user_id == user_id,
            JobMatch.state != "dismissed",
            JobMatch.eligibility_status != "ineligible",
            discovery.visible_to(user_id),
            Job.title.op("~*", is_comparison=True)(TECH_TITLE),
            *window(prefs, now),
        )
    )


def run(
    db: Session,
    user_id: uuid.UUID,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    batch: int = SCREEN_BATCH,
) -> dict[str, int]:
    prefs = discovery.get_preferences(db, user_id)
    now = utcnow()
    fetched = closed = 0

    todo = db.execute(
        _base(user_id, prefs, now)
        .where(
            Job.description == "",  # board sources (Greenhouse, Lever, Ashby) already have it
            or_(
                Job.description_status.is_(None),
                and_(
                    Job.description_status == "retry",
                    Job.description_fetched_at < now - RETRY_AFTER,
                ),
            )
        )
        .order_by(Job.posted_at.desc(), Job.id)
        .limit(batch)
    ).all()
    if todo:
        jobs = [job for _, job in todo]
        postings = asyncio.run(_fetch([j.application_url for j in jobs], transport))
        for job, posting in zip(jobs, postings, strict=True):
            job.description_status, job.description_fetched_at = posting.status, now
            if posting.status == "fetched" and len(posting.text) > len(job.description or ""):
                job.description = posting.text
            fetched += posting.status == "fetched"
            closed += posting.status == "closed"
        db.commit()
        for job in jobs:  # eligibility again, now on the full posting
            matching.ensure_match(db, user_id, job)

    scored = _score(db, user_id, prefs, now)
    db.commit()
    logger.info(
        "screening user_id=%s fetched=%s closed=%s scored=%s", user_id, fetched, closed, scored
    )
    return {"descriptions_fetched": fetched, "closed": closed, "scored": scored}


async def _fetch(urls: list[str], transport):
    async with Fetcher(transport) as fetcher:
        return await fetcher.many(urls)


def _score(db: Session, user_id: uuid.UUID, prefs: JobPreferences | None, now: datetime) -> int:
    """Score eligible roles whose inputs changed, and re-band all of them (thresholds may
    have changed). An AI score stands until the posting or profile changes."""
    candidate, _ = matching._candidate(db, user_id)
    interests = list(prefs.interests) if prefs is not None else []
    apply_min = prefs.apply_min_score if prefs is not None else 75
    review_min = prefs.review_min_score if prefs is not None else 55
    scored = 0
    for m, job in db.execute(_base(user_id, prefs, now)).all():
        if m.relevance_inputs != m.inputs_hash or m.relevance_score is None:
            result = scoring.score(
                job.title, job.description or "", interests=interests, skills=candidate.skills
            )
            m.relevance_score, m.relevance_reason = result.value, result.reason
            m.relevance_by, m.relevance_inputs = "rules", m.inputs_hash
            scored += 1
        m.relevance = scoring.band(m.relevance_score, apply_min, review_min)
    return scored
