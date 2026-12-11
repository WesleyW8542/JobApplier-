import uuid
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, status

from app.api.deps import AuthDep, DbDep, SettingsDep
from app.api.uploads import read_upload
from app.models.knowledge import KnowledgeFile
from app.services.knowledge import service as knowledge
from app.services.knowledge.retrieval import retrieve
from app.services.knowledge.schemas import (
    ImportOut,
    KnowledgeFileCreate,
    KnowledgeFileDetail,
    KnowledgeFileOut,
    KnowledgeFileUpdate,
    SearchHit,
    TemplatesOut,
)

router = APIRouter(prefix="/knowledge")


def _get_or_404(db, user_id: uuid.UUID, file_id: uuid.UUID) -> KnowledgeFile:
    file = knowledge.get_file(db, user_id, file_id)
    if file is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    return file


def _handle(exc: knowledge.KnowledgeError) -> HTTPException:
    if isinstance(exc, knowledge.PathTakenError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


@router.get("/files", response_model=list[KnowledgeFileOut])
def list_my_files(ctx: AuthDep, db: DbDep) -> list[KnowledgeFile]:
    return knowledge.list_files(db, ctx.user.id)


@router.post("/files", response_model=KnowledgeFileDetail, status_code=status.HTTP_201_CREATED)
def create_my_file(body: KnowledgeFileCreate, ctx: AuthDep, db: DbDep) -> KnowledgeFile:
    try:
        return knowledge.create_file(db, ctx.user.id, body.path, body.content)
    except knowledge.KnowledgeError as exc:
        raise _handle(exc) from exc


@router.get("/files/{file_id}", response_model=KnowledgeFileDetail)
def get_my_file(file_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> KnowledgeFile:
    return _get_or_404(db, ctx.user.id, file_id)


@router.patch("/files/{file_id}", response_model=KnowledgeFileDetail)
def update_my_file(
    file_id: uuid.UUID, body: KnowledgeFileUpdate, ctx: AuthDep, db: DbDep
) -> KnowledgeFile:
    file = _get_or_404(db, ctx.user.id, file_id)
    try:
        return knowledge.update_file(db, file, body.path, body.content)
    except knowledge.KnowledgeError as exc:
        raise _handle(exc) from exc


@router.delete("/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_file(file_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> None:
    knowledge.delete_file(db, _get_or_404(db, ctx.user.id, file_id))


@router.post("/import", response_model=ImportOut)
def import_vault(
    request: Request,
    ctx: AuthDep,
    db: DbDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
) -> knowledge.ImportResult:
    """Import the .md files of a zipped folder or Obsidian vault. Existing files are kept."""
    data = read_upload(request, file, settings)
    try:
        return knowledge.import_zip(db, ctx.user.id, data)
    except knowledge.KnowledgeError as exc:
        raise _handle(exc) from exc


@router.post("/templates", response_model=TemplatesOut)
def add_starter_templates(ctx: AuthDep, db: DbDep) -> TemplatesOut:
    return TemplatesOut(created=knowledge.add_templates(db, ctx.user.id))


@router.get("/search", response_model=list[SearchHit])
def search_knowledge(
    ctx: AuthDep,
    db: DbDep,
    q: Annotated[str, Query(min_length=1, max_length=1000)],
    k: Annotated[int, Query(ge=1, le=20)] = 5,
) -> list[SearchHit]:
    return [
        SearchHit(
            chunk_id=h.chunk_id,
            file_id=h.file_id,
            file_path=h.file_path,
            heading=h.heading,
            snippet=h.snippet,
            score=h.score,
        )
        for h in retrieve(db, ctx.user.id, q, k)
    ]
