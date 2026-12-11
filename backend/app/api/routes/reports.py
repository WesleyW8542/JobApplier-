import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import AuthDep, DbDep, SettingsDep
from app.services.reports import mailer, service
from app.services.reports.schemas import (
    NotificationSettingsIn,
    NotificationSettingsOut,
    ReportDetail,
    ReportPreview,
    ReportSettingsStatus,
    ReportSummary,
)

router = APIRouter(prefix="/reports")


@router.get("/settings", response_model=ReportSettingsStatus)
def get_settings(ctx: AuthDep, db: DbDep, settings: SettingsDep) -> ReportSettingsStatus:
    return ReportSettingsStatus(
        settings=NotificationSettingsOut.model_validate(service.get_settings(db, ctx.user.id)),
        email_configured=mailer.configured(settings),
        recipient=ctx.user.email,
        unread=service.unread_count(db, ctx.user.id),
    )


@router.put("/settings", response_model=NotificationSettingsOut)
def update_settings(body: NotificationSettingsIn, ctx: AuthDep, db: DbDep):
    return service.update_settings(db, ctx.user.id, body)


@router.post("/preview", response_model=ReportPreview)
def preview(ctx: AuthDep, db: DbDep, settings: SettingsDep):
    """Build today's report on the spot without storing or sending it."""
    return service.preview(db, settings, ctx.user.id)


@router.get("", response_model=list[ReportSummary])
def list_reports(ctx: AuthDep, db: DbDep, limit: Annotated[int, Query(ge=1, le=100)] = 30):
    return service.list_reports(db, ctx.user.id, limit)


@router.get("/{report_id}", response_model=ReportDetail)
def get_report(report_id: uuid.UUID, ctx: AuthDep, db: DbDep):
    report = service.get_report(db, ctx.user.id, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    return report
