import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile

from app.api.deps import AuthDep, DbDep, RecentAuthDep
from app.services.credentials import backup, formats, service, transfer
from app.services.credentials.schemas import (
    AccountIn,
    AccountOut,
    AccountUpdate,
    AuditOut,
    BackupExportIn,
    CredentialOut,
    CsvExportIn,
    ImportPreviewEntry,
    ImportPreviewOut,
    ImportResultOut,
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


NO_STORE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d")


def _read(file: UploadFile) -> bytes:
    data = file.file.read(formats.MAX_FILE_BYTES + 1)
    if len(data) > formats.MAX_FILE_BYTES:
        raise HTTPException(413, "This file is too large.")
    return data


def _transfer_error(exc: Exception) -> HTTPException:
    if isinstance(exc, formats.FormatError | backup.BackupError):
        return HTTPException(422, str(exc))
    return _error(exc)


# Declared before /{account_id} routes. Every transfer endpoint needs a recent password check.
@router.post("/export/backup")
def export_backup(body: BackupExportIn, request: Request, ctx: RecentAuthDep,
                  db: DbDep) -> Response:
    try:
        data = transfer.export_backup(db, request.app.state.vault, ctx.user.id,
                                      body.passphrase.get_secret_value())
    except (service.AccountConflict, VaultUnavailable, backup.BackupError) as exc:
        raise _transfer_error(exc) from exc
    name = f"jobapplier-credentials-{_stamp()}.jabackup"
    return Response(data, media_type="application/json",
                    headers={**NO_STORE, "Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/export/csv")
def export_csv(body: CsvExportIn, request: Request, ctx: RecentAuthDep, db: DbDep) -> Response:
    try:
        text = transfer.export_csv(db, request.app.state.vault, ctx.user.id, body.flavor)
    except (service.AccountConflict, VaultUnavailable) as exc:
        raise _transfer_error(exc) from exc
    name = f"jobapplier-{body.flavor}-{_stamp()}.csv"
    return Response(text, media_type="text/csv; charset=utf-8",
                    headers={**NO_STORE, "Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/import/preview", response_model=ImportPreviewOut)
def import_preview(
    request: Request,
    response: Response,
    ctx: RecentAuthDep,
    db: DbDep,
    file: Annotated[UploadFile, File()],
    passphrase: Annotated[str | None, Form(max_length=1024)] = None,
) -> ImportPreviewOut:
    try:
        fmt, entries = transfer.preview(db, request.app.state.vault, ctx.user.id, _read(file),
                                        passphrase or None)
    except (formats.FormatError, VaultUnavailable) as exc:
        raise _transfer_error(exc) from exc
    response.headers.update(NO_STORE)
    return ImportPreviewOut(format=fmt,
                            entries=[ImportPreviewEntry(**e.__dict__) for e in entries])


@router.post("/import", response_model=ImportResultOut)
def import_accounts(
    request: Request,
    ctx: RecentAuthDep,
    db: DbDep,
    file: Annotated[UploadFile, File()],
    selected: Annotated[str, Form(max_length=20_000, pattern=r"^\d+(,\d+)*$")],
    passphrase: Annotated[str | None, Form(max_length=1024)] = None,
) -> ImportResultOut:
    indexes = {int(i) for i in selected.split(",")}
    try:
        imported, skipped = transfer.import_selected(
            db, request.app.state.vault, ctx.user.id, _read(file), passphrase or None, indexes)
    except (formats.FormatError, service.AccountConflict, VaultUnavailable) as exc:
        raise _transfer_error(exc) from exc
    return ImportResultOut(imported=imported, skipped=skipped)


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
