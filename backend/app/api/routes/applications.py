import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.deps import AuthDep, DbDep, SettingsDep
from app.services.applications import service
from app.services.applications.schemas import (
    ApplicationDetail,
    ApplicationOut,
    DryRunIn,
    ResolveIn,
    SubmitIn,
)
from app.services.automation import service as automation

router = APIRouter(prefix="/applications")


@router.get("")
def list_my_applications(
    ctx: AuthDep,
    db: DbDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ApplicationOut]:
    return service.list_applications(db, ctx.user.id, limit, offset)


@router.post("/by-job/{job_id}")
def prepare_application(job_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> ApplicationDetail:
    try:
        return service.prepare(db, ctx.user.id, job_id)
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Job not found.") from exc
    except service.DuplicatePosting as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/{application_id}/resolve")
def resolve_application(
    application_id: uuid.UUID, body: ResolveIn, ctx: AuthDep, db: DbDep
) -> ApplicationDetail:
    """Say whether an unconfirmed submission reached the employer."""
    try:
        return service.resolve_unverified(db, ctx.user.id, application_id, arrived=body.arrived)
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Application not found.") from exc
    except service.NotUnverified as exc:
        raise HTTPException(409, "Only an unconfirmed submission can be resolved.") from exc


@router.get("/{application_id}")
def read_application(application_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> ApplicationDetail:
    try:
        return service.get_detail(db, ctx.user.id, application_id)
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Application not found.") from exc


@router.delete("/{application_id}", status_code=204)
def dismiss_application(application_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> Response:
    """Not for me: remove an unsent application and stop automation applying to the job."""
    try:
        service.dismiss(db, ctx.user.id, application_id)
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Application not found.") from exc
    except service.AlreadySent as exc:
        raise HTTPException(409, "This application was already sent.") from exc
    return Response(status_code=204)


@router.post("/{application_id}/dry-run")
def dry_run_application(
    application_id: uuid.UUID,
    body: DryRunIn,
    request: Request,
    ctx: AuthDep,
    db: DbDep,
    settings: SettingsDep,
) -> ApplicationDetail:
    try:
        return service.dry_run(
            db,
            ctx.user.id,
            application_id,
            body.request_id,
            request.app.state.storage,
            live=settings.employer_submission,
            vault=request.app.state.vault,
        )
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Application not found.") from exc


@router.post("/{application_id}/submit")
def submit_application(
    application_id: uuid.UUID,
    body: SubmitIn,
    ctx: AuthDep,
    db: DbDep,
    settings: SettingsDep,
) -> ApplicationDetail:
    """Review mode: approve one reviewed preview. The background worker fills the form
    again and submits it; the status moves from ``submitting`` to the outcome."""
    if (body.target == "employer") != settings.employer_submission:
        raise HTTPException(409, "The submission target changed. Open a new preview.")
    prefs = automation.get_settings(db, ctx.user.id, lock=True)
    if settings.automation_paused or prefs.paused:
        raise HTTPException(409, "Automation is paused. Resume it before submitting.")
    if automation.effective_mode(prefs, settings.max_operating_mode.value) == "dry_run":
        raise HTTPException(409, "You're in Dry run mode. Switch to Review mode on Automation.")
    if service.submissions_today(db, ctx.user.id) >= prefs.submissions_daily_limit:
        raise HTTPException(409, "You've reached today's submission limit.")
    try:
        detail, _ = service.request_submit(
            db,
            ctx.user.id,
            application_id,
            body.request_id,
            by="user",
            live=settings.employer_submission,
        )
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Application not found.") from exc
    except service.NotReadyToSubmit as exc:
        raise HTTPException(409, str(exc)) from exc
    return detail


@router.get("/{application_id}/screenshot")
def read_screenshot(application_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> Response:
    try:
        screenshot = service.get_screenshot(db, ctx.user.id, application_id)
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Preview not found.") from exc
    return Response(
        screenshot,
        media_type="image/png",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
