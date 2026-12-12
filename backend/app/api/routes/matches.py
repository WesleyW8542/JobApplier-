import uuid

from fastapi import APIRouter, HTTPException, Request, status

from app.api.deps import AuthDep, DbDep
from app.models.jobs import Job
from app.services.ai.router import AIUnavailableError, NoProviderConfiguredError
from app.services.discovery import service as discovery
from app.services.matching import service as matching
from app.services.matching.schemas import MatchDetail, RefreshResult, StateIn

router = APIRouter(prefix="/matches")


def _job_or_404(db, user_id: uuid.UUID, job_id: uuid.UUID) -> Job:
    job = discovery.get_job(db, user_id, job_id)  # visibility: only boards the user follows
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
    return job


@router.post("/refresh", response_model=RefreshResult)
def refresh_matches(ctx: AuthDep, db: DbDep) -> RefreshResult:
    updated, total = matching.refresh(db, ctx.user.id)
    return RefreshResult(updated=updated, total=total)


@router.get("/{job_id}", response_model=MatchDetail)
def get_match(job_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> MatchDetail:
    job = _job_or_404(db, ctx.user.id, job_id)
    return matching.detail(matching.ensure_match(db, ctx.user.id, job), job)


@router.post("/{job_id}/ai-score", response_model=MatchDetail)
async def ai_score_match(
    job_id: uuid.UUID, request: Request, ctx: AuthDep, db: DbDep
) -> MatchDetail:
    job = _job_or_404(db, ctx.user.id, job_id)
    try:
        match = await matching.ai_score(db, request.app.state.ai_router, ctx.user.id, job)
    except NoProviderConfiguredError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except AIUnavailableError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "No AI provider could score this job. Your rules score still applies.",
                "attempts": [
                    {"provider": a.provider.value, "outcome": a.outcome} for a in exc.attempts
                ],
            },
        ) from exc
    return matching.detail(match, job)


@router.put("/{job_id}/state", response_model=MatchDetail)
def set_match_state(job_id: uuid.UUID, body: StateIn, ctx: AuthDep, db: DbDep) -> MatchDetail:
    job = _job_or_404(db, ctx.user.id, job_id)
    match = matching.ensure_match(db, ctx.user.id, job)
    return matching.detail(matching.set_state(db, match, body.state), job)
