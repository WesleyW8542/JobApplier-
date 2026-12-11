"""Unauthenticated system endpoints. They must never return user data."""

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app import __version__
from app.core.config import Environment, OperatingMode

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    version: str


class SystemInfoResponse(BaseModel):
    version: str
    environment: Environment
    default_operating_mode: OperatingMode
    # Components report "not_configured" until the milestone that wires them up.
    components: dict[str, str]


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__)


@router.get("/system/info", response_model=SystemInfoResponse)
def system_info(request: Request) -> SystemInfoResponse:
    settings = request.app.state.settings
    return SystemInfoResponse(
        version=__version__,
        environment=settings.environment,
        default_operating_mode=settings.default_operating_mode,
        components={
            "api": "ok",
            "database": "not_configured",
            "task_queue": "not_configured",
            "ai_providers": "not_configured",
            "email": "not_configured",
        },
    )
