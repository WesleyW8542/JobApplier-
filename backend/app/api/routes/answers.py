import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import AuthDep, DbDep
from app.models.knowledge import Answer
from app.services.answers import service as answers
from app.services.answers.schemas import (
    AnswerDetail,
    AnswerIn,
    AnswerOut,
    AnswerSuggestion,
    AnswerUpdate,
    AnswerVersionOut,
)

router = APIRouter(prefix="/answers")


def _get_or_404(db, user_id: uuid.UUID, answer_id: uuid.UUID) -> Answer:
    answer = answers.get_answer(db, user_id, answer_id)
    if answer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found.")
    return answer


def _detail(db, answer: Answer) -> AnswerDetail:
    return AnswerDetail(
        **AnswerOut.model_validate(answer).model_dump(),
        versions=[AnswerVersionOut.model_validate(v) for v in answers.list_versions(db, answer)],
    )


@router.get("", response_model=list[AnswerOut])
def list_my_answers(ctx: AuthDep, db: DbDep) -> list[Answer]:
    return answers.list_answers(db, ctx.user.id)


@router.post("", response_model=AnswerDetail, status_code=status.HTTP_201_CREATED)
def create_my_answer(body: AnswerIn, ctx: AuthDep, db: DbDep) -> AnswerDetail:
    try:
        return _detail(db, answers.create_answer(db, ctx.user.id, body))
    except answers.AnswerError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


# Declared before /{answer_id} so "suggest" isn't parsed as an id.
@router.get("/suggest", response_model=list[AnswerSuggestion])
def suggest_answers(
    ctx: AuthDep,
    db: DbDep,
    question: Annotated[str, Query(min_length=1, max_length=1000)],
    company: Annotated[str | None, Query(max_length=200)] = None,
    k: Annotated[int, Query(ge=1, le=20)] = 5,
) -> list[AnswerSuggestion]:
    return [
        AnswerSuggestion(**AnswerOut.model_validate(a).model_dump(), score=score)
        for a, score in answers.suggest(db, ctx.user.id, question, company, k)
    ]


@router.get("/{answer_id}", response_model=AnswerDetail)
def get_my_answer(answer_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> AnswerDetail:
    return _detail(db, _get_or_404(db, ctx.user.id, answer_id))


@router.patch("/{answer_id}", response_model=AnswerDetail)
def update_my_answer(
    answer_id: uuid.UUID, body: AnswerUpdate, ctx: AuthDep, db: DbDep
) -> AnswerDetail:
    answer = answers.update_answer(db, _get_or_404(db, ctx.user.id, answer_id), body)
    return _detail(db, answer)


@router.post("/{answer_id}/versions/{version}/restore", response_model=AnswerDetail)
def restore_my_answer_version(
    answer_id: uuid.UUID, version: int, ctx: AuthDep, db: DbDep
) -> AnswerDetail:
    answer = _get_or_404(db, ctx.user.id, answer_id)
    try:
        return _detail(db, answers.restore_version(db, answer, version))
    except answers.AnswerError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.delete("/{answer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_answer(answer_id: uuid.UUID, ctx: AuthDep, db: DbDep) -> None:
    answers.delete_answer(db, _get_or_404(db, ctx.user.id, answer_id))
