"""Manage a user's questions and the approval boundary for browser filling."""

import hashlib
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import redact
from app.models.application import Application, ApplicationEvent
from app.models.automation import AutomationSettings
from app.models.clarification import Clarification
from app.models.jobs import Job
from app.services.ai.router import AIRouter, AIUnavailableError, NoProviderConfiguredError
from app.services.answers.schemas import AnswerIn
from app.services.answers.service import create_answer
from app.services.applications.service import ApplicationNotFound, lock_application
from app.services.clarifications import grounding, salary
from app.services.clarifications.schemas import ApprovalIn, ClarificationOut, QuestionIn
from app.services.profile.service import get_profile

_MAX_QUESTIONS = 12


class ClarificationNotFound(Exception):
    pass


class ClarificationConflict(Exception):
    pass


def _owned(user_id: uuid.UUID):
    return (
        select(Clarification, Job)
        .join(Application, Application.id == Clarification.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(Clarification.user_id == user_id, Application.user_id == user_id)
    )


def _out(item: Clarification, job: Job) -> ClarificationOut:
    return ClarificationOut(
        id=item.id,
        application_id=item.application_id,
        company=job.company,
        title=job.title,
        question=item.question,
        sensitive=item.sensitive,
        status=item.status,
        reason=item.reason,
        suggestion=item.suggestion,
        citations=item.citations,
        approved_answer=item.approved_answer,
        answer_id=item.answer_id,
        created_at=item.created_at,
    )


def _get(
    db: Session, user_id: uuid.UUID, item_id: uuid.UUID, *, lock: bool = False
) -> tuple[Clarification, Job]:
    query = _owned(user_id).where(Clarification.id == item_id)
    if lock:
        query = query.with_for_update(of=Clarification).execution_options(populate_existing=True)
    row = db.execute(query).one_or_none()
    if row is None:
        raise ClarificationNotFound
    return row[0], row[1]


def list_items(
    db: Session,
    user_id: uuid.UUID,
    application_id: uuid.UUID | None,
    *,
    pending_only: bool,
    limit: int,
    offset: int,
) -> list[ClarificationOut]:
    query = _owned(user_id)
    if application_id is not None:
        query = query.where(Clarification.application_id == application_id)
    if pending_only:
        query = query.where(Clarification.status == "pending")
    rows = db.execute(
        query.order_by(Clarification.created_at.desc(), Clarification.id)
        .limit(limit)
        .offset(offset)
    )
    return [_out(item, job) for item, job in rows]


def question_key(question: str) -> str:
    return hashlib.sha256(" ".join(question.casefold().split()).encode()).hexdigest()


def ask(
    db: Session,
    user_id: uuid.UUID,
    application: Application,
    job: Job,
    question: str,
    *,
    sensitive: bool = False,
) -> tuple[Clarification, bool]:
    """Add one question to a locked application without committing. Returns the item and
    whether it is new. Raises ``ClarificationConflict`` past the per-application cap."""
    key = question_key(question)
    scope = (Clarification.user_id == user_id, Clarification.application_id == application.id)
    existing = db.scalar(select(Clarification).where(*scope, Clarification.question_key == key))
    if existing is not None:
        if sensitive and not existing.sensitive and existing.status == "pending":
            existing.sensitive = True
            existing.reason = "sensitive"
            existing.suggestion = None
            existing.citations = []
        return existing, False
    count = db.scalar(select(func.count()).select_from(Clarification).where(*scope))
    if count >= _MAX_QUESTIONS:
        raise ClarificationConflict(f"An application can have up to {_MAX_QUESTIONS} questions.")

    credential = grounding.is_credential_question(question)
    sensitive = credential or sensitive or grounding.is_sensitive(question)
    reason = "credential" if credential else "sensitive" if sensitive else "review"
    suggestion, citations = None, []
    if not credential and salary.is_salary_expectation(question):
        # Pay is per role: answered from the posting and the user's minimum, never from AI,
        # and kept out of the shared answer library (sensitive).
        drafted = salary.suggest(job, get_profile(db, user_id))
        sensitive = True
        if drafted:
            suggestion, citations = drafted
            reason = "salary"
    item = Clarification(
        user_id=user_id,
        application_id=application.id,
        question=question,
        question_key=key,
        sensitive=sensitive,
        reason=reason,
        suggestion=suggestion,
        citations=citations,
    )
    db.add(item)
    db.flush()
    return item, True


def add_question(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, body: QuestionIn
) -> ClarificationOut:
    try:
        application = lock_application(db, user_id, application_id)
    except ApplicationNotFound as exc:
        raise ClarificationNotFound from exc
    if application.submitted_at is not None:
        raise ClarificationConflict("This application has already been submitted.")
    job = db.get(Job, application.job_id)
    item, created = ask(db, user_id, application, job, body.question, sensitive=body.sensitive)
    if not created:
        db.commit()
        return _out(item, job)
    if application.status != "awaiting_answers":
        application.status = "awaiting_answers"
        application.screenshot = None
        application.missing_fields = []
        application.resume_attached = False
        db.add(
            ApplicationEvent(
                user_id=user_id,
                application_id=application.id,
                status="awaiting_answers",
            )
        )
    db.commit()
    return _out(item, job)


async def suggest_answer(
    db: Session, user_id: uuid.UUID, item_id: uuid.UUID, router: AIRouter
) -> ClarificationOut:
    item, job = _get(db, user_id, item_id)
    if item.status != "pending" or item.sensitive:
        return _out(item, job)
    revision = item.updated_at
    selected = []
    suggestion = None
    reason = "insufficient_evidence"
    if not grounding.is_sensitive(job.company):
        passages = grounding.get_passages(db, user_id, item.question, job)
        sources = {passage.source for passage in passages}
        company_question = grounding.company_interest(item.question, job.company)
        from_profile = "candidate" in sources
        if passages and (not company_question or {"candidate", "employer"} <= sources):
            instructions = db.scalar(
                select(AutomationSettings.application_instructions).where(
                    AutomationSettings.user_id == user_id
                )
            )
            guidance = grounding.safe_guidance(instructions or [])
            request = (
                grounding.build_profile_request(item.question, job, passages, guidance=guidance)
                if from_profile
                else grounding.build_request(
                    item.question, job.company, passages, guidance=guidance
                )
            )
            try:
                routed = await router.run(db, user_id, request)
            except NoProviderConfiguredError:
                reason = "provider_setup"
            except AIUnavailableError:
                reason = "provider_unavailable"
            else:
                if from_profile:
                    suggestion, selected = grounding.verified_profile_draft(
                        routed.result.output, passages, needs_employer=company_question
                    )
                    if suggestion:
                        reason = "drafted_for_review"
                else:
                    selected = grounding.verified_passages(routed.result.output, passages)
                    if selected:
                        suggestion = " ".join(p.text for p in selected)
                        reason = "grounded"

    # The router commits usage records. Reload under a lock before storing a suggestion.
    item, job = _get(db, user_id, item_id, lock=True)
    if item.status == "pending" and item.updated_at == revision and not item.sensitive:
        item.reason = reason
        item.suggestion = suggestion
        item.citations = [{"label": p.label, "quote": p.text} for p in selected]
    db.commit()
    return _out(item, job)


def resolve(
    db: Session,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
    approval: ApprovalIn | None,
) -> ClarificationOut:
    item, _ = _get(db, user_id, item_id)
    try:
        application = lock_application(db, user_id, item.application_id)
    except ApplicationNotFound as exc:
        raise ClarificationNotFound from exc
    item, job = _get(db, user_id, item_id, lock=True)
    target = "approved" if approval is not None else "skipped"
    if item.status != "pending":
        if item.status == target and (approval is None or item.approved_answer == approval.answer):
            return _out(item, job)
        raise ClarificationConflict("This question has already been resolved.")
    if approval is not None and (
        grounding.is_credential_question(item.question)
        or redact(approval.answer) != approval.answer
    ):
        raise ClarificationConflict(
            "Use Skip question for passwords, tokens or verification codes."
        )
    item.status = target
    if approval is not None:
        item.approved_answer = approval.answer
        # Sensitive answers remain attached to this application only.
        if not item.sensitive and not grounding.is_sensitive(approval.answer):
            answer = create_answer(
                db,
                user_id,
                AnswerIn(
                    question=item.question,
                    answer=approval.answer,
                    category=approval.category,
                    company=job.company if approval.company_specific else None,
                ),
                commit=False,
            )
            item.answer_id = answer.id
        if item.approved_answer != item.suggestion:
            item.suggestion = None
            item.citations = []
    pending = db.scalar(
        select(Clarification.id)
        .where(
            Clarification.user_id == user_id,
            Clarification.application_id == application.id,
            Clarification.id != item.id,
            Clarification.status == "pending",
        )
        .limit(1)
    )
    if pending is None:
        application.status = "ready_to_resume"
        db.add(
            ApplicationEvent(
                user_id=user_id,
                application_id=application.id,
                status="ready_to_resume",
            )
        )
    db.commit()
    return _out(item, job)
