"""Knowledge file CRUD, vault import and starter templates. Scoped by ``user_id``."""

import io
import logging
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk, KnowledgeFile
from app.services.knowledge.chunking import chunk_markdown
from app.services.knowledge.paths import InvalidPathError, normalize_path

logger = logging.getLogger(__name__)

MAX_FILE_CHARS = 100_000
MAX_FILES_PER_USER = 500
MAX_IMPORT_UNCOMPRESSED = 20 * 1024 * 1024
TEMPLATES_DIR = Path(__file__).parent / "templates"
# Obsidian internals and OS clutter that should never be imported.
_IGNORED_PARTS = {".obsidian", ".trash", ".git", "__MACOSX", ".DS_Store"}


class KnowledgeError(Exception):
    """Message is safe to show to the user."""


class PathTakenError(KnowledgeError):
    pass


@dataclass
class ImportResult:
    created: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # already existed, left untouched
    rejected: list[str] = field(default_factory=list)  # invalid names, too large, not UTF-8


def _title(path: str) -> str:
    return PurePosixPath(path).stem


def _reindex(db: Session, file: KnowledgeFile) -> None:
    db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.file_id == file.id))
    db.add_all(
        KnowledgeChunk(
            user_id=file.user_id,
            file_id=file.id,
            position=c.position,
            heading=c.heading,
            content=c.content,
        )
        for c in chunk_markdown(file.content, _title(file.path))
    )


def _check_content(content: str) -> None:
    if len(content) > MAX_FILE_CHARS:
        raise KnowledgeError(f"Files are limited to {MAX_FILE_CHARS:,} characters.")


def _count(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(KnowledgeFile).where(KnowledgeFile.user_id == user_id)
        )
        or 0
    )


def list_files(db: Session, user_id: uuid.UUID) -> list[KnowledgeFile]:
    return list(
        db.scalars(
            select(KnowledgeFile)
            .where(KnowledgeFile.user_id == user_id)
            .order_by(KnowledgeFile.path)
        )
    )


def get_file(db: Session, user_id: uuid.UUID, file_id: uuid.UUID) -> KnowledgeFile | None:
    return db.scalar(
        select(KnowledgeFile).where(KnowledgeFile.id == file_id, KnowledgeFile.user_id == user_id)
    )


def _path_or_error(raw: str) -> str:
    try:
        return normalize_path(raw)
    except InvalidPathError as exc:
        raise KnowledgeError(str(exc)) from exc


def create_file(db: Session, user_id: uuid.UUID, path: str, content: str) -> KnowledgeFile:
    path = _path_or_error(path)
    _check_content(content)
    if _count(db, user_id) >= MAX_FILES_PER_USER:
        raise KnowledgeError(f"You can have at most {MAX_FILES_PER_USER} files.")
    file = KnowledgeFile(user_id=user_id, path=path, content=content)
    db.add(file)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise PathTakenError(f"A file named “{path}” already exists.") from exc
    _reindex(db, file)
    db.commit()
    return file


def update_file(
    db: Session, file: KnowledgeFile, path: str | None, content: str | None
) -> KnowledgeFile:
    if path is not None:
        file.path = _path_or_error(path)
    if content is not None:
        _check_content(content)
        file.content = content
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise PathTakenError(f"A file named “{file.path}” already exists.") from exc
    _reindex(db, file)  # heading trail uses the file title, so rename re-chunks too
    db.commit()
    return file


def delete_file(db: Session, file: KnowledgeFile) -> None:
    db.delete(file)  # chunks cascade
    db.commit()


def import_zip(db: Session, user_id: uuid.UUID, data: bytes) -> ImportResult:
    """Import .md files from a zipped folder or Obsidian vault. Existing paths are skipped."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise KnowledgeError("That isn't a valid .zip file.") from exc
    entries = [
        i
        for i in zf.infolist()
        if not i.is_dir()
        and i.filename.lower().endswith(".md")
        and not _IGNORED_PARTS & set(PurePosixPath(i.filename.replace("\\", "/")).parts)
    ]
    if sum(i.file_size for i in entries) > MAX_IMPORT_UNCOMPRESSED:
        raise KnowledgeError("The archive is too large when unpacked.")

    names = [PurePosixPath(i.filename.replace("\\", "/")) for i in entries]
    # Drop a shared top folder ("MyVault/notes.md" -> "notes.md").
    if names and all(len(n.parts) > 1 for n in names) and len({n.parts[0] for n in names}) == 1:
        names = [PurePosixPath(*n.parts[1:]) for n in names]

    existing = {f.path.lower() for f in list_files(db, user_id)}
    room = MAX_FILES_PER_USER - len(existing)
    result = ImportResult()
    for info, name in zip(entries, names, strict=True):
        raw_name = str(name)
        try:
            path = normalize_path(raw_name)
            content = zf.read(info).decode("utf-8-sig")
            _check_content(content)
        except (InvalidPathError, UnicodeDecodeError, KnowledgeError):
            result.rejected.append(raw_name)
            continue
        if path.lower() in existing:
            result.skipped.append(path)
            continue
        if room <= 0:
            result.rejected.append(raw_name)
            continue
        file = KnowledgeFile(user_id=user_id, path=path, content=content)
        db.add(file)
        db.flush()
        _reindex(db, file)
        existing.add(path.lower())
        room -= 1
        result.created.append(path)
    db.commit()
    logger.info(
        "knowledge import user_id=%s created=%d skipped=%d rejected=%d",
        user_id,
        len(result.created),
        len(result.skipped),
        len(result.rejected),
    )
    return result


def add_templates(db: Session, user_id: uuid.UUID) -> list[str]:
    """Create any starter template files the user doesn't have yet."""
    existing = {f.path.lower() for f in list_files(db, user_id)}
    created = []
    for template in sorted(TEMPLATES_DIR.glob("*.md")):
        if template.name.lower() in existing:
            continue
        file = KnowledgeFile(
            user_id=user_id, path=template.name, content=template.read_text(encoding="utf-8")
        )
        db.add(file)
        db.flush()
        _reindex(db, file)
        created.append(template.name)
    db.commit()
    return created
