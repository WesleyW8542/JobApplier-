"""Document lifecycle. Every function takes ``user_id`` and scopes queries by it."""

import hashlib
import logging
import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.document import Document
from app.services.documents import extraction, parsing
from app.services.documents.schemas import ApplyExtraction, DocumentKind, DocumentUpdate
from app.services.documents.storage import FileStorage
from app.services.profile import service as profiles
from app.services.profile.schemas import ProfileIn

logger = logging.getLogger(__name__)


class DocumentError(Exception):
    """Message is safe to show to the user."""


class DuplicateDocumentError(DocumentError):
    pass


class DocumentTooLargeError(DocumentError):
    pass


def list_documents(db: Session, user_id: uuid.UUID) -> list[Document]:
    return list(
        db.scalars(
            select(Document).where(Document.user_id == user_id).order_by(Document.created_at.desc())
        )
    )


def get_document(db: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
    # Scoped lookup: another user's ID simply isn't found (callers return 404).
    return db.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user_id)
    )


def _parse_into(doc: Document, data: bytes, file_type: parsing.FileType) -> None:
    """Parse before anything is stored: unreadable or locked files are rejected outright,
    since they'd be just as useless when uploaded to a job application."""
    try:
        text = parsing.extract_text(data, file_type)
    except parsing.UnsupportedFileError as exc:
        raise DocumentError(str(exc)) from exc
    doc.parse_status, doc.parse_error, doc.text_content = "parsed", None, text
    doc.extraction = extraction.as_dict(extraction.extract(text, doc.kind))
    doc.extraction_status = "pending_review"


def _validate(data: bytes, max_bytes: int) -> tuple[parsing.FileType, str]:
    if len(data) == 0:
        raise DocumentError("The file is empty.")
    if len(data) > max_bytes:
        raise DocumentTooLargeError(f"Files must be under {max_bytes // (1024 * 1024)} MB.")
    try:
        file_type = parsing.detect_type(data)
    except parsing.UnsupportedFileError as exc:
        raise DocumentError(str(exc)) from exc
    return file_type, hashlib.sha256(data).hexdigest()


def _ensure_unique(
    db: Session, user_id: uuid.UUID, sha: str, exclude: uuid.UUID | None = None
) -> None:
    query = select(Document.id).where(Document.user_id == user_id, Document.sha256 == sha)
    if exclude:
        query = query.where(Document.id != exclude)
    if db.scalar(query):
        raise DuplicateDocumentError("You've already uploaded this file.")


def create_document(
    db: Session,
    storage: FileStorage,
    user_id: uuid.UUID,
    *,
    data: bytes,
    filename: str | None,
    kind: DocumentKind,
    max_bytes: int,
) -> Document:
    file_type, sha = _validate(data, max_bytes)
    _ensure_unique(db, user_id, sha)

    has_default = db.scalar(
        select(Document.id).where(
            Document.user_id == user_id, Document.kind == kind.value, Document.is_default.is_(True)
        )
    )
    doc = Document(
        user_id=user_id,
        kind=kind.value,
        label=None,
        is_default=has_default is None,
        filename=parsing.sanitize_filename(filename),
        content_type=file_type.content_type,
        size_bytes=len(data),
        sha256=sha,
        storage_key="",
    )
    _parse_into(doc, data, file_type)
    doc.storage_key = storage.put(user_id, data, file_type.extension)
    db.add(doc)
    try:
        db.commit()
    except IntegrityError as exc:  # concurrent duplicate upload
        db.rollback()
        storage.delete(doc.storage_key)
        raise DuplicateDocumentError("You've already uploaded this file.") from exc
    logger.info(
        "document uploaded user_id=%s document_id=%s status=%s", user_id, doc.id, doc.parse_status
    )
    return doc


def replace_file(
    db: Session,
    storage: FileStorage,
    doc: Document,
    *,
    data: bytes,
    filename: str | None,
    max_bytes: int,
) -> Document:
    file_type, sha = _validate(data, max_bytes)
    _ensure_unique(db, doc.user_id, sha, exclude=doc.id)
    old_key = doc.storage_key
    _parse_into(doc, data, file_type)  # raises before anything is written
    doc.storage_key = storage.put(doc.user_id, data, file_type.extension)
    doc.filename = parsing.sanitize_filename(filename)
    doc.content_type, doc.size_bytes, doc.sha256 = file_type.content_type, len(data), sha
    db.commit()
    storage.delete(old_key)  # only after the new version is safely recorded
    return doc


def update_document(db: Session, doc: Document, body: DocumentUpdate) -> Document:
    if "label" in body.model_fields_set:
        doc.label = body.label or None
    if body.kind is not None and body.kind.value != doc.kind:
        doc.kind, doc.is_default = body.kind.value, False
        if doc.text_content is not None:  # re-run extraction for the new kind
            doc.extraction = extraction.as_dict(extraction.extract(doc.text_content, doc.kind))
            doc.extraction_status = "pending_review"
    if body.is_default:
        db.execute(
            update(Document)
            .where(
                Document.user_id == doc.user_id, Document.kind == doc.kind, Document.id != doc.id
            )
            .values(is_default=False)
        )
        doc.is_default = True
    db.commit()
    return doc


def delete_document(db: Session, storage: FileStorage, doc: Document) -> None:
    key, user_id, kind, was_default = doc.storage_key, doc.user_id, doc.kind, doc.is_default
    db.delete(doc)
    db.flush()
    if was_default:  # promote the newest remaining document of that kind
        nxt = db.scalar(
            select(Document)
            .where(Document.user_id == user_id, Document.kind == kind)
            .order_by(Document.created_at.desc())
        )
        if nxt:
            nxt.is_default = True
    db.commit()
    storage.delete(key)


def apply_extraction(db: Session, doc: Document, body: ApplyExtraction) -> None:
    """Merge user-approved values into the profile, then mark the review done."""
    current = profiles.get_profile(db, doc.user_id)
    data = current.model_dump()

    for field in (
        "full_name",
        "email",
        "phone",
        "linkedin_url",
        "github_url",
        "website_url",
        "location",
    ):
        value = getattr(body, field)
        if value is not None:
            data[field] = value

    known = {s.lower() for s in data["skills"]}
    for skill in body.skills:
        if skill.lower() not in known:
            data["skills"].append(skill)
            known.add(skill.lower())

    def same_school(a: dict, b: dict) -> bool:
        return a["school"].lower() == b["school"].lower()

    def same_job(a: dict, b: dict) -> bool:
        return (a["company"].lower(), a["title"].lower()) == (
            b["company"].lower(),
            b["title"].lower(),
        )

    def same_project(a: dict, b: dict) -> bool:
        return a["name"].lower() == b["name"].lower()

    for key, items, same in (
        ("education", body.education, same_school),
        ("experiences", body.experiences, same_job),
        ("projects", body.projects, same_project),
    ):
        for new in items:
            entry = new.model_dump()
            match = next((e for e in data[key] if same(e, entry)), None)
            if match is None:
                data[key].append(entry)
            else:  # fill gaps only; never overwrite what the user already confirmed
                for field, value in entry.items():
                    if match.get(field) in (None, "", []) and value not in (None, "", []):
                        match[field] = value

    # Set before replace_profile, whose commit then saves both changes atomically.
    doc.extraction_status = "reviewed"
    profiles.replace_profile(db, doc.user_id, ProfileIn.model_validate(data))


def reextract(db: Session, doc: Document) -> Document:
    """Read an already-uploaded file again with the current extractor, for review."""
    if doc.text_content is None:
        raise DocumentError("No text could be read from this file. Upload a text-based PDF.")
    doc.extraction = extraction.as_dict(extraction.extract(doc.text_content, doc.kind))
    doc.extraction_status = "pending_review"
    db.commit()
    return doc


def dismiss_extraction(db: Session, doc: Document) -> None:
    doc.extraction_status = "reviewed"
    db.commit()
