"""Unauthenticated system endpoints. They must never return user data."""

import logging

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.api.deps import AuthDep, DbDep
from app.core.config import Environment, OperatingMode
from app.models.email import EmailConnection
from app.services.ai.service import usable_configs
from app.services.automation.service import worker_online

logger = logging.getLogger(__name__)
router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    version: str


class SystemInfoResponse(BaseModel):
    version: str
    environment: Environment
    default_operating_mode: OperatingMode
    # Public health and private readiness share this response shape.
    components: dict[str, str]


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__)


def _database_status(request: Request) -> str:
    try:
        with request.app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except SQLAlchemyError:
        logger.warning("database health check failed", exc_info=True)
        return "unavailable"


@router.get("/system/info", response_model=SystemInfoResponse)
def system_info(request: Request) -> SystemInfoResponse:
    settings = request.app.state.settings
    return SystemInfoResponse(
        version=__version__,
        environment=settings.environment,
        default_operating_mode=settings.default_operating_mode,
        components={
            "api": "ok",
            "database": _database_status(request),
        },
    )


@router.get("/system/readiness", response_model=SystemInfoResponse)
def readiness(request: Request, ctx: AuthDep, db: DbDep) -> SystemInfoResponse:
    result = system_info(request)
    settings = request.app.state.settings
    if result.components["database"] != "ok":
        result.components.update(
            task_queue="unavailable", ai_providers="unavailable", email="unavailable"
        )
        return result
    rows = db.scalars(
        select(EmailConnection.status).where(EmailConnection.user_id == ctx.user.id)
    ).all()
    result.components.update(
        task_queue="paused"
        if settings.automation_paused
        else "ok"
        if worker_online(db)
        else "offline",
        ai_providers="configured"
        if usable_configs(db, ctx.user.id, settings)
        else "not_configured",
        email="connected" if "connected" in rows else "reconnect" if rows else "not_configured",
    )
    return result
