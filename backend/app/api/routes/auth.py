import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, StringConstraints

from app.api.deps import AuthDep, DbDep, SettingsDep
from app.core.config import Settings
from app.services.auth import account_deletion
from app.services.auth import service as auth

router = APIRouter(prefix="/auth")

# Length over complexity rules (NIST SP 800-63B). 128 cap bounds argon2 input.
Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]
LoginPassword = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class RegisterIn(BaseModel):
    email: EmailStr
    password: Password


class LoginIn(BaseModel):
    email: EmailStr
    password: LoginPassword


class ReauthIn(BaseModel):
    password: LoginPassword


class DeleteAccountIn(BaseModel):
    password: LoginPassword
    confirm_email: EmailStr  # typed again, so a stray click can't delete an account


class MeOut(BaseModel):
    id: uuid.UUID
    email: str


def _set_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,  # not readable by JavaScript
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/register", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, response: Response, db: DbDep, settings: SettingsDep) -> MeOut:
    try:
        user = auth.register(db, body.email, body.password)
    except auth.EmailTakenError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    issued = auth.create_session(db, settings, user)
    db.commit()
    _set_cookie(response, settings, issued.token)
    return MeOut(id=user.id, email=user.email)


@router.post("/login", response_model=MeOut)
def login(body: LoginIn, response: Response, db: DbDep, settings: SettingsDep) -> MeOut:
    try:
        user = auth.authenticate(db, settings, body.email, body.password)
    except auth.AccountLockedError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except auth.InvalidCredentialsError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    issued = auth.create_session(db, settings, user)
    db.commit()
    _set_cookie(response, settings, issued.token)
    return MeOut(id=user.id, email=user.email)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(ctx: AuthDep, response: Response, db: DbDep, settings: SettingsDep) -> None:
    auth.revoke_session(db, ctx.token)
    db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")


@router.get("/me", response_model=MeOut)
def me(ctx: AuthDep) -> MeOut:
    return MeOut(id=ctx.user.id, email=ctx.user.email)


@router.post("/reauth", status_code=status.HTTP_204_NO_CONTENT)
def reauth(body: ReauthIn, ctx: AuthDep, db: DbDep, settings: SettingsDep) -> None:
    """Confirm the password again before a sensitive operation."""
    try:
        auth.reauthenticate(db, settings, ctx.session, ctx.user, body.password)
    except auth.InvalidCredentialsError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    db.commit()


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    body: DeleteAccountIn,
    request: Request,
    response: Response,
    ctx: AuthDep,
    db: DbDep,
    settings: SettingsDep,
) -> None:
    """Permanently delete the account and everything it owns."""
    if body.confirm_email.casefold() != ctx.user.email.casefold():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Type your account email to confirm.")
    try:
        auth.reauthenticate(db, settings, ctx.session, ctx.user, body.password)
    except auth.InvalidCredentialsError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    with httpx.Client(
        transport=getattr(request.app.state, "email_transport", None),
        timeout=8.0,
        follow_redirects=False,
    ) as client:
        account_deletion.delete_account(
            db, request.app.state.vault, request.app.state.storage, client, ctx.user.id
        )
    response.delete_cookie(settings.session_cookie_name, path="/")
