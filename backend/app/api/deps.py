"""Shared FastAPI dependencies: settings, DB session, current user."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import get_db
from app.models.user import User, UserSession
from app.services.auth import service as auth


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
DbDep = Annotated[Session, Depends(get_db)]


@dataclass
class AuthContext:
    user: User
    session: UserSession
    token: str


def get_auth(request: Request, db: DbDep, settings: SettingsDep) -> AuthContext:
    token = request.cookies.get(settings.session_cookie_name)
    resolved = auth.resolve_session(db, token) if token else None
    if resolved is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in.")
    session, user = resolved
    return AuthContext(user=user, session=session, token=token)


AuthDep = Annotated[AuthContext, Depends(get_auth)]


def require_recent_auth(ctx: AuthDep, settings: SettingsDep) -> AuthContext:
    """Gate for sensitive operations (credential reveal/export, account deletion)."""
    if not auth.has_recent_auth(settings, ctx.session):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail={"code": "reauth_required", "message": "Confirm your password to continue."},
        )
    return ctx


RecentAuthDep = Annotated[AuthContext, Depends(require_recent_auth)]
