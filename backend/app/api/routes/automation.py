from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import AuthDep, DbDep, RecentAuthDep, SettingsDep
from app.services.applications import service as applications
from app.services.automation import service
from app.services.automation.schemas import (
    ApplicationInstructionsIn,
    AutomationSettingsIn,
    AutomationSettingsOut,
    AutomationStatus,
    ModeIn,
    RunNowOut,
    TaskOut,
)

router = APIRouter(prefix="/automation")


@router.get("/status", response_model=AutomationStatus)
def status(ctx: AuthDep, db: DbDep, settings: SettingsDep) -> AutomationStatus:
    prefs = service.get_settings(db, ctx.user.id)
    mode = service.effective_mode(
        prefs, settings.max_operating_mode.value, live=settings.employer_submission
    )
    return AutomationStatus(
        settings=AutomationSettingsOut.model_validate(prefs),
        worker_online=service.worker_online(db),
        worker_last_seen=service.worker_last_seen(db),
        globally_paused=settings.automation_paused,
        employer_submission=settings.employer_submission,
        operating_mode=mode,
        max_operating_mode=settings.max_operating_mode.value,
        submissions_today=applications.submissions_today(db, ctx.user.id),
        review_application_id=(
            service.next_review_application(db, ctx.user.id, live=settings.employer_submission)
            if mode == "review"
            else None
        ),
        task_counts=service.counts(db, ctx.user.id),
    )


# Raising the mode lets the app submit, so it needs a fresh password check; lowering it is
# also allowed through here, and Pause always works without one.
@router.put("/mode", response_model=AutomationSettingsOut)
def set_mode(body: ModeIn, ctx: RecentAuthDep, db: DbDep, settings: SettingsDep):
    try:
        return service.set_mode(
            db,
            ctx.user.id,
            body.mode,
            settings.max_operating_mode.value,
            acknowledged=body.acknowledge_autonomous,
            live=settings.employer_submission,
        )
    except service.ModeNotAllowed as exc:
        raise HTTPException(409, str(exc)) from exc


@router.put("/settings", response_model=AutomationSettingsOut)
def update(body: AutomationSettingsIn, ctx: AuthDep, db: DbDep):
    return service.update_settings(db, ctx.user.id, body)


# Pausing must always be one click away, so it needs no password re-check.
@router.post("/pause", response_model=AutomationSettingsOut)
def pause(ctx: AuthDep, db: DbDep):
    return service.set_paused(db, ctx.user.id, True)


@router.post("/resume", response_model=AutomationSettingsOut)
def resume(ctx: AuthDep, db: DbDep):
    return service.set_paused(db, ctx.user.id, False)


@router.post("/run-now", response_model=RunNowOut)
def run_now(ctx: AuthDep, db: DbDep) -> RunNowOut:
    if service.get_settings(db, ctx.user.id).paused:
        return RunNowOut(queued=False, message="Automation is paused. Resume it first.")
    if service.run_now(db, ctx.user.id):
        return RunNowOut(queued=True, message="Queued: discovery and matching will run next.")
    return RunNowOut(queued=False, message="Already queued in the last minute.")


@router.put("/instructions", status_code=204)
def save_instructions(body: ApplicationInstructionsIn, ctx: AuthDep, db: DbDep) -> None:
    service.save_instructions(db, ctx.user.id, body.application_instructions)


@router.post("/stop", response_model=RunNowOut)
def stop_applying(ctx: AuthDep, db: DbDep) -> RunNowOut:
    service.stop_applying(db, ctx.user.id)
    return RunNowOut(
        queued=False,
        message="Auto-apply is off. Submissions you already approved still go through.",
    )


@router.post("/start", response_model=RunNowOut)
def start_applying(
    body: ApplicationInstructionsIn, ctx: AuthDep, db: DbDep, settings: SettingsDep
) -> RunNowOut:
    if settings.automation_paused:
        raise HTTPException(409, "Background automation is paused on this server.")
    try:
        queued = service.start_applying(
            db,
            ctx.user.id,
            settings.max_operating_mode.value,
            body.application_instructions,
            live=settings.employer_submission,
        )
    except service.ModeNotAllowed as exc:
        raise HTTPException(409, str(exc)) from exc
    message = (
        "Auto-apply is on. It checks your sources now and then every 10 minutes."
        if queued
        else "Instructions saved. Discovery was already queued this minute."
    )
    return RunNowOut(queued=queued, message=message)


@router.get("/tasks", response_model=list[TaskOut])
def tasks(ctx: AuthDep, db: DbDep, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    return service.list_tasks(db, ctx.user.id, limit)
