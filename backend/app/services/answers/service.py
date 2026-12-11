"""Answer library: answers the user confirmed and chose to reuse, with version history.

Reuse rule: an answer with ``company`` set is company-specific ("Why do you want to work
at Example Corp?") and is only ever suggested for that same company. General answers
(``company`` is NULL) can be suggested anywhere.
"""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.knowledge import Answer, AnswerVersion
from app.services.answers.schemas import AnswerIn, AnswerUpdate
from app.services.knowledge.retrieval import build_or_query

MAX_ANSWERS_PER_USER = 1000


class AnswerError(Exception):
    """Message is safe to show to the user."""


def list_answers(db: Session, user_id: uuid.UUID) -> list[Answer]:
    return list(
        db.scalars(
            select(Answer).where(Answer.user_id == user_id).order_by(Answer.updated_at.desc())
        )
    )


def get_answer(db: Session, user_id: uuid.UUID, answer_id: uuid.UUID) -> Answer | None:
    return db.scalar(select(Answer).where(Answer.id == answer_id, Answer.user_id == user_id))


def list_versions(db: Session, answer: Answer) -> list[AnswerVersion]:
    return list(
        db.scalars(
            select(AnswerVersion)
            .where(AnswerVersion.answer_id == answer.id, AnswerVersion.user_id == answer.user_id)
            .order_by(AnswerVersion.version.desc())
        )
    )


def create_answer(
    db: Session, user_id: uuid.UUID, data: AnswerIn, *, commit: bool = True
) -> Answer:
    count = db.scalar(select(func.count()).select_from(Answer).where(Answer.user_id == user_id))
    if (count or 0) >= MAX_ANSWERS_PER_USER:
        raise AnswerError(f"You can save at most {MAX_ANSWERS_PER_USER} answers.")
    answer = Answer(
        user_id=user_id,
        question=data.question,
        category=data.category.value,
        company=data.company,
        answer=data.answer,
        version=1,
    )
    db.add(answer)
    db.flush()
    db.add(AnswerVersion(user_id=user_id, answer_id=answer.id, version=1, answer=data.answer))
    if commit:
        db.commit()
    return answer


def update_answer(db: Session, answer: Answer, data: AnswerUpdate) -> Answer:
    if data.question is not None:
        answer.question = data.question
    if data.category is not None:
        answer.category = data.category.value
    if data.clear_company:
        answer.company = None
    elif data.company is not None:
        answer.company = data.company
    if data.answer is not None and data.answer != answer.answer:
        answer.version += 1
        answer.answer = data.answer
        db.add(
            AnswerVersion(
                user_id=answer.user_id,
                answer_id=answer.id,
                version=answer.version,
                answer=data.answer,
            )
        )
    db.commit()
    return answer


def restore_version(db: Session, answer: Answer, version: int) -> Answer:
    """Make an old version current again, recorded as a new version (history is append-only)."""
    old = db.scalar(
        select(AnswerVersion).where(
            AnswerVersion.answer_id == answer.id,
            AnswerVersion.user_id == answer.user_id,
            AnswerVersion.version == version,
        )
    )
    if old is None:
        raise AnswerError("That version doesn't exist.")
    return update_answer(db, answer, AnswerUpdate(answer=old.answer))


def delete_answer(db: Session, answer: Answer) -> None:
    db.delete(answer)  # versions cascade
    db.commit()


def suggest(
    db: Session, user_id: uuid.UUID, question: str, company: str | None, k: int = 5
) -> list[tuple[Answer, float]]:
    """Saved answers to similar questions, never another company's specific answers."""
    q = build_or_query(question)
    if q is None:
        return []
    tsquery = func.to_tsquery("english", q)
    rank = func.ts_rank_cd(Answer.search, tsquery, 32).label("rank")
    scope = Answer.company.is_(None)
    if company and company.strip():
        scope = or_(scope, func.lower(Answer.company) == company.strip().lower())
    rows = db.execute(
        select(Answer, rank)
        .where(Answer.user_id == user_id, scope, Answer.search.op("@@")(tsquery))
        .order_by(rank.desc(), Answer.updated_at.desc())
        .limit(max(1, min(k, 20)))
    ).all()
    return [(a, round(float(r), 4)) for a, r in rows]
