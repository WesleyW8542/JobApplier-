"""Match lifecycle: refresh rules results for visible jobs, AI-score on demand, triage state."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.jobs import Job
from app.models.matching import JobMatch
from app.services.ai.router import AIRouter
from app.services.discovery import service as discovery
from app.services.knowledge.retrieval import retrieve
from app.services.matching import ai as match_ai
from app.services.matching.rules import Candidate, build_candidate, evaluate, inputs_hash
from app.services.matching.schemas import MatchDetail, MatchState, MatchSummary
from app.services.matching.signals import read_posting
from app.services.profile.service import get_profile

logger = logging.getLogger(__name__)


def _candidate(db: Session, user_id: uuid.UUID) -> tuple[Candidate, str]:
    candidate = build_candidate(get_profile(db, user_id), discovery.get_preferences(db, user_id))
    return candidate, candidate.fingerprint()


def _apply(match: JobMatch, job: Job, candidate: Candidate, digest: str) -> None:
    status, checks, score, detail = evaluate(job, candidate)
    match.eligibility_status, match.eligibility = status, checks
    match.rules_score, match.rules_detail, match.inputs_hash = score, detail, digest
    match.score = match_ai.blend(match.ai_score, score) if match.ai_score is not None else score


def refresh(db: Session, user_id: uuid.UUID) -> tuple[int, int]:
    """Recompute rules results for visible jobs whose inputs changed. Cheap when nothing did."""
    candidate, cand_fp = _candidate(db, user_id)
    jobs = db.scalars(select(Job).where(discovery.visible_to(user_id))).all()
    existing = {
        m.job_id: m for m in db.scalars(select(JobMatch).where(JobMatch.user_id == user_id))
    }
    updated = 0
    for job in jobs:
        digest = inputs_hash(cand_fp, job)
        match = existing.get(job.id)
        if match is not None and match.inputs_hash == digest:
            continue
        if match is None:
            match = JobMatch(user_id=user_id, job_id=job.id, state=MatchState.new.value)
            db.add(match)
        _apply(match, job, candidate, digest)
        updated += 1
    db.commit()
    return updated, len(jobs)


def ensure_match(db: Session, user_id: uuid.UUID, job: Job) -> JobMatch:
    candidate, cand_fp = _candidate(db, user_id)
    digest = inputs_hash(cand_fp, job)
    match = db.scalar(
        select(JobMatch).where(JobMatch.user_id == user_id, JobMatch.job_id == job.id)
    )
    if match is None:
        match = JobMatch(user_id=user_id, job_id=job.id, state=MatchState.new.value)
        db.add(match)
    if match.inputs_hash != digest:
        _apply(match, job, candidate, digest)
        db.commit()
    return match


async def ai_score(db: Session, router: AIRouter, user_id: uuid.UUID, job: Job) -> JobMatch:
    """Raises NoProviderConfiguredError / AIUnavailableError for the route to report."""
    match = ensure_match(db, user_id, job)
    profile = get_profile(db, user_id)
    candidate, _ = _candidate(db, user_id)
    signals = read_posting(job.title, job.description or "")
    notes = retrieve(db, user_id, " ".join([job.title, *signals.skills]), k=3)
    facts = match_ai.candidate_facts(profile, candidate.skills, notes)
    request = match_ai.build_request(job, facts, match.eligibility)

    routed = await router.run(db, user_id, request)
    result = routed.result
    match.ai_score = int(result.output["score"])
    match.ai_explanation = match_ai.ground(result.output, facts)
    match.ai_provider, match.ai_model = result.provider.value, result.model
    match.ai_inputs_hash, match.ai_scored_at = match.inputs_hash, datetime.now(UTC)
    match.score = match_ai.blend(match.ai_score, match.rules_score)
    db.commit()
    logger.info(
        "job match ai-scored user_id=%s job_id=%s provider=%s",
        user_id,
        job.id,
        result.provider.value,
    )
    return match


def set_state(db: Session, match: JobMatch, state: MatchState) -> JobMatch:
    match.state = state.value
    db.commit()
    return match


def summary(match: JobMatch) -> MatchSummary:
    return MatchSummary(
        score=match.score,
        rules_score=match.rules_score,
        ai_score=match.ai_score,
        eligibility_status=match.eligibility_status,
        state=match.state,
        ai_stale=match.ai_inputs_hash is not None and match.ai_inputs_hash != match.inputs_hash,
        relevance_score=match.relevance_score,
        relevance=match.relevance if match.relevance_score is not None else None,
    )


def detail(match: JobMatch, job: Job | None = None) -> MatchDetail:
    return MatchDetail(
        **summary(match).model_dump(),
        job_id=match.job_id,
        eligibility=match.eligibility,
        rules_detail=match.rules_detail,
        ai_explanation=match.ai_explanation,
        ai_provider=match.ai_provider,
        ai_model=match.ai_model,
        ai_scored_at=match.ai_scored_at,
        relevance_reason=match.relevance_reason,
        relevance_by=match.relevance_by,
        description_status=job.description_status if job is not None else None,
    )
