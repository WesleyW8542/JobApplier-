import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.deps import AuthDep, DbDep
from app.services.applications import service
from app.services.applications.schemas import ApplicationDetail, ApplicationOut, DryRunIn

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


@router.get("/{application_id}")
def read_application(application_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> ApplicationDetail:
    try:
        return service.get_detail(db, ctx.user.id, application_id)
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Application not found.") from exc


@router.post("/{application_id}/dry-run")
def dry_run_application(
    application_id: uuid.UUID, body: DryRunIn, request: Request, ctx: AuthDep, db: DbDep
) -> ApplicationDetail:
    try:
        return service.dry_run(
            db, ctx.user.id, application_id, body.request_id, request.app.state.storage
        )
    except service.ApplicationNotFound as exc:
        raise HTTPException(404, "Application not found.") from exc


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
