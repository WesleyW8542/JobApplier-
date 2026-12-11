import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.deps import AuthDep, DbDep
from app.services.answers.service import AnswerError
from app.services.clarifications import service
from app.services.clarifications.schemas import ApprovalIn, ClarificationOut, QuestionIn

router = APIRouter(prefix="/clarifications")


@router.get("")
def list_clarifications(
    ctx: AuthDep,
    db: DbDep,
    application_id: uuid.UUID | None = None,
    pending_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ClarificationOut]:
    return service.list_items(
        db, ctx.user.id, application_id, pending_only=pending_only, limit=limit, offset=offset
    )


@router.post("/by-application/{application_id}")
def add_question(
    application_id: uuid.UUID, body: QuestionIn, ctx: AuthDep, db: DbDep
) -> ClarificationOut:
    try:
        return service.add_question(db, ctx.user.id, application_id, body)
    except service.ClarificationNotFound as exc:
        raise HTTPException(404, "Application not found.") from exc
    except service.ClarificationConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/{item_id}/suggest")
async def suggest_answer(
    item_id: uuid.UUID, request: Request, ctx: AuthDep, db: DbDep
) -> ClarificationOut:
    try:
        return await service.suggest_answer(db, ctx.user.id, item_id, request.app.state.ai_router)
    except service.ClarificationNotFound as exc:
        raise HTTPException(404, "Clarification not found.") from exc


def _resolve(
    item_id: uuid.UUID, ctx: AuthDep, db: DbDep, approval: ApprovalIn | None
) -> ClarificationOut:
    try:
        return service.resolve(db, ctx.user.id, item_id, approval)
    except service.ClarificationNotFound as exc:
        raise HTTPException(404, "Clarification not found.") from exc
    except (service.ClarificationConflict, AnswerError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/{item_id}/approve")
def approve(item_id: uuid.UUID, body: ApprovalIn, ctx: AuthDep, db: DbDep) -> ClarificationOut:
    return _resolve(item_id, ctx, db, body)


@router.post("/{item_id}/skip")
def skip(item_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> ClarificationOut:
    return _resolve(item_id, ctx, db, None)
