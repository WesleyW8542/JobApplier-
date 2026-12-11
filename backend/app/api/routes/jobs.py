import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import select

from app.api.deps import AuthDep, DbDep, SettingsDep
from app.models.automation import AutomationSettings
from app.models.jobs import Job, JobSource
from app.services.discovery import service as discovery
from app.services.discovery.base import EmploymentType
from app.services.discovery.internships import InternshipTrack
from app.services.discovery.schemas import (
    FetchResult,
    JobDetail,
    JobOut,
    JobPage,
    JobRefOut,
    PreferencesIO,
    SourceIn,
    SourceOut,
    SourceUpdate,
)
from app.services.matching import service as matching

router = APIRouter(prefix="/jobs")


def _transport(request: Request):
    # Tests inject an httpx.MockTransport here; production uses the real network.
    return getattr(request.app.state, "discovery_transport", None)


def _source_or_404(db, user_id: uuid.UUID, source_id: uuid.UUID) -> JobSource:
    source = discovery.get_source(db, user_id, source_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source not found.")
    return source


async def _fetch(request: Request, db, source: JobSource) -> FetchResult:
    outcome = await discovery.fetch_source(db, source, transport=_transport(request))
    return FetchResult(
        source=SourceOut.model_validate(source),
        fetched=outcome.fetched,
        message=outcome.message,
        new_jobs=outcome.new_jobs,
        closed_jobs=outcome.closed_jobs,
    )


@router.get("", response_model=JobPage)
def list_my_jobs(
    ctx: AuthDep,
    db: DbDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    days: Annotated[int | None, Query(ge=1, le=365)] = None,
    first_seen_days: Annotated[int | None, Query(ge=1, le=365)] = None,
    internship_track: InternshipTrack | None = None,
    remote: bool = False,
    employment_type: EmploymentType | None = None,
    verified_only: bool = False,
    include_closed: bool = False,
    matches_preferences: bool = False,
    recommended: bool = False,
    saved_only: bool = False,
    include_dismissed: bool = False,
    sort: Literal["recent", "score"] = "recent",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> JobPage:
    filters = discovery.JobFilters(
        q=q.strip() if q and q.strip() else None,
        days=days,
        first_seen_days=first_seen_days,
        internship_track=internship_track,
        remote=remote,
        employment_type=employment_type.value if employment_type else None,
        verified_only=verified_only,
        include_closed=include_closed,
        matches_preferences=matches_preferences,
        recommended=recommended,
        saved_only=saved_only,
        include_dismissed=include_dismissed,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    rows, total = discovery.list_jobs(db, ctx.user.id, filters)
    items = [
        JobOut.model_validate(job).model_copy(
            update={"match": matching.summary(match) if match else None}
        )
        for job, match in rows
    ]
    return JobPage(items=items, total=total)


# Declared before /{job_id} so these paths aren't parsed as ids.
@router.get("/sources", response_model=list[SourceOut])
def list_my_sources(ctx: AuthDep, db: DbDep) -> list[JobSource]:
    return discovery.list_sources(db, ctx.user.id)


@router.post("/sources", response_model=SourceOut, status_code=status.HTTP_201_CREATED)
def add_my_source(body: SourceIn, ctx: AuthDep, db: DbDep) -> JobSource:
    try:
        return discovery.add_source(db, ctx.user.id, body.kind, body.identifier)
    except discovery.DiscoveryError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.patch("/sources/{source_id}", response_model=SourceOut)
def update_my_source(
    source_id: uuid.UUID, body: SourceUpdate, ctx: AuthDep, db: DbDep
) -> JobSource:
    return discovery.set_enabled(db, _source_or_404(db, ctx.user.id, source_id), body.enabled)


@router.delete("/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_source(source_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> None:
    discovery.delete_source(db, _source_or_404(db, ctx.user.id, source_id))


@router.post("/sources/{source_id}/fetch", response_model=FetchResult)
async def fetch_my_source(
    source_id: uuid.UUID, request: Request, ctx: AuthDep, db: DbDep
) -> FetchResult:
    return await _fetch(request, db, _source_or_404(db, ctx.user.id, source_id))


@router.post("/fetch", response_model=list[FetchResult])
async def fetch_all_my_sources(request: Request, ctx: AuthDep, db: DbDep) -> list[FetchResult]:
    sources = [s for s in discovery.list_sources(db, ctx.user.id) if s.enabled]
    return [await _fetch(request, db, s) for s in sources]


@router.post("/live", response_model=list[FetchResult])
async def check_live_sources(
    request: Request, ctx: AuthDep, db: DbDep, settings: SettingsDep
) -> list[FetchResult]:
    paused = db.scalar(
        select(AutomationSettings.paused).where(AutomationSettings.user_id == ctx.user.id)
    )
    if settings.automation_paused or paused:
        return []
    return [await _fetch(request, db, source) for source in discovery.due_sources(db, ctx.user.id)]


@router.get("/preferences", response_model=PreferencesIO)
def read_my_preferences(ctx: AuthDep, db: DbDep) -> PreferencesIO:
    prefs = discovery.get_preferences(db, ctx.user.id)
    return PreferencesIO.model_validate(prefs) if prefs else PreferencesIO()


@router.put("/preferences", response_model=PreferencesIO)
def write_my_preferences(body: PreferencesIO, ctx: AuthDep, db: DbDep) -> PreferencesIO:
    return PreferencesIO.model_validate(discovery.update_preferences(db, ctx.user.id, body))


@router.get("/{job_id}", response_model=JobDetail)
def get_my_job(job_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> JobDetail:
    job: Job | None = discovery.get_job(db, ctx.user.id, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
    refs = discovery.job_refs(db, ctx.user.id, job)
    return JobDetail(
        **JobOut.model_validate(job).model_dump(),
        description=job.description,
        sources=[
            JobRefOut(source=r.source, board=r.board, url=r.url, active=r.active) for r in refs
        ],
    )
