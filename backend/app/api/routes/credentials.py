import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.deps import AuthDep, DbDep, RecentAuthDep
from app.services.credentials import service
from app.services.credentials.schemas import (
    AccountIn,
    AccountOut,
    AccountUpdate,
    AuditOut,
    CredentialOut,
)
from app.services.credentials.vault import VaultUnavailable

router = APIRouter(prefix="/credentials")


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, service.AccountNotFound):
        return HTTPException(404, "Career account not found.")
    if isinstance(exc, service.AccountConflict):
        return HTTPException(409, str(exc))
    return HTTPException(503, str(exc))


@router.get("", response_model=list[AccountOut])
def accounts(ctx: AuthDep, db: DbDep):
    return service.list_accounts(db, ctx.user.id)


@router.get("/audit", response_model=list[AuditOut])
def audit(ctx: AuthDep, db: DbDep, limit: Annotated[int, Query(ge=1, le=100)] = 25):
    return service.audit_events(db, ctx.user.id, limit)


@router.post("", status_code=201, response_model=AccountOut)
def create(body: AccountIn, request: Request, ctx: RecentAuthDep, db: DbDep):
    try:
        return service.create_account(db, request.app.state.vault, ctx.user.id, body)
    except (service.AccountConflict, VaultUnavailable) as exc:
        raise _error(exc) from exc


@router.patch("/{account_id}", response_model=AccountOut)
def update(
    account_id: uuid.UUID,
    body: AccountUpdate,
    request: Request,
    ctx: RecentAuthDep,
    db: DbDep,
):
    try:
        return service.update_account(db, request.app.state.vault, ctx.user.id, account_id, body)
    except (service.AccountNotFound, VaultUnavailable) as exc:
        raise _error(exc) from exc


@router.post("/{account_id}/reveal")
def reveal(
    account_id: uuid.UUID,
    request: Request,
    response: Response,
    ctx: RecentAuthDep,
    db: DbDep,
) -> CredentialOut:
    try:
        credentials = service.reveal_account(db, request.app.state.vault, ctx.user.id, account_id)
    except (service.AccountNotFound, VaultUnavailable) as exc:
        raise _error(exc) from exc
    response.headers["Cache-Control"] = "private, no-store"
    return credentials


@router.delete("/{account_id}", status_code=204)
def delete(account_id: uuid.UUID, ctx: RecentAuthDep, db: DbDep) -> None:
    try:
        service.delete_account(db, ctx.user.id, account_id)
    except service.AccountNotFound as exc:
        raise _error(exc) from exc
