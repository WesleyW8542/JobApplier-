import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile, status

from app.api.deps import AuthDep, DbDep, SettingsDep
from app.core.config import Settings
from app.models.document import Document
from app.services.documents import service as documents
from app.services.documents.schemas import (
    ApplyExtraction,
    DocumentDetail,
    DocumentKind,
    DocumentOut,
    DocumentUpdate,
)
from app.services.documents.storage import FileStorage

router = APIRouter(prefix="/documents")

TEXT_PREVIEW_CHARS = 3000


def _storage(request: Request) -> FileStorage:
    return request.app.state.storage


def _read_upload(request: Request, file: UploadFile, settings: Settings) -> bytes:
    # Reject oversized bodies early when the client declares the size.
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.max_upload_bytes + 64 * 1024:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is too large.")
    data = file.file.read(settings.max_upload_bytes + 1)  # never read more than the cap
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is too large.")
    return data


def _get_or_404(db, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    doc = documents.get_document(db, user_id, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return doc


def _detail(doc: Document) -> DocumentDetail:
    out = DocumentDetail.model_validate(
        {
            **DocumentOut.model_validate(doc).model_dump(),
            "extraction": doc.extraction,
            "text_preview": (doc.text_content or "")[:TEXT_PREVIEW_CHARS] or None,
        }
    )
    return out


def _handle(exc: documents.DocumentError) -> HTTPException:
    if isinstance(exc, documents.DuplicateDocumentError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, documents.DocumentTooLargeError):
        return HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(exc))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


@router.get("", response_model=list[DocumentOut])
def list_my_documents(ctx: AuthDep, db: DbDep) -> list[Document]:
    return documents.list_documents(db, ctx.user.id)


@router.post("", response_model=DocumentDetail, status_code=status.HTTP_201_CREATED)
def upload_document(
    request: Request,
    ctx: AuthDep,
    db: DbDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    kind: Annotated[DocumentKind, Form()],
) -> DocumentDetail:
    data = _read_upload(request, file, settings)
    try:
        doc = documents.create_document(
            db,
            _storage(request),
            ctx.user.id,
            data=data,
            filename=file.filename,
            kind=kind,
            max_bytes=settings.max_upload_bytes,
        )
    except documents.DocumentError as exc:
        raise _handle(exc) from exc
    return _detail(doc)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_my_document(document_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> DocumentDetail:
    return _detail(_get_or_404(db, ctx.user.id, document_id))


@router.patch("/{document_id}", response_model=DocumentOut)
def update_my_document(
    document_id: uuid.UUID, body: DocumentUpdate, ctx: AuthDep, db: DbDep
) -> Document:
    return documents.update_document(db, _get_or_404(db, ctx.user.id, document_id), body)


@router.put("/{document_id}/file", response_model=DocumentDetail)
def replace_my_document_file(
    document_id: uuid.UUID,
    request: Request,
    ctx: AuthDep,
    db: DbDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
) -> DocumentDetail:
    doc = _get_or_404(db, ctx.user.id, document_id)
    data = _read_upload(request, file, settings)
    try:
        doc = documents.replace_file(
            db,
            _storage(request),
            doc,
            data=data,
            filename=file.filename,
            max_bytes=settings.max_upload_bytes,
        )
    except documents.DocumentError as exc:
        raise _handle(exc) from exc
    return _detail(doc)


@router.get("/{document_id}/file")
def download_my_document(
    document_id: uuid.UUID, request: Request, ctx: AuthDep, db: DbDep
) -> Response:
    doc = _get_or_404(db, ctx.user.id, document_id)
    data = _storage(request).get(doc.storage_key)
    disposition = "inline" if doc.content_type == "application/pdf" else "attachment"
    return Response(
        content=data,
        media_type=doc.content_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(doc.filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_document(document_id: uuid.UUID, request: Request, ctx: AuthDep, db: DbDep) -> None:
    documents.delete_document(db, _storage(request), _get_or_404(db, ctx.user.id, document_id))


@router.post("/{document_id}/apply", status_code=status.HTTP_204_NO_CONTENT)
def apply_my_extraction(
    document_id: uuid.UUID, body: ApplyExtraction, ctx: AuthDep, db: DbDep
) -> None:
    """Copy reviewed suggestions into the profile."""
    documents.apply_extraction(db, _get_or_404(db, ctx.user.id, document_id), body)


@router.post("/{document_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def dismiss_my_extraction(document_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> None:
    documents.dismiss_extraction(db, _get_or_404(db, ctx.user.id, document_id))
