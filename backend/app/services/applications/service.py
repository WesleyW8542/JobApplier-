"""Persist application drafts and run a private, local browser preview."""

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.application import Application, ApplicationEvent
from app.models.clarification import Clarification
from app.models.document import Document
from app.models.jobs import Job
from app.services.applications import browser
from app.services.applications.preview import preview_with_questions
from app.services.applications.schemas import ApplicationDetail, ApplicationEventOut, ApplicationOut
from app.services.discovery.service import get_job
from app.services.documents.storage import FileStorage
from app.services.profile.service import get_profile


class ApplicationNotFound(Exception):
    pass


def _owned(user_id: uuid.UUID):
    return select(Application).where(Application.user_id == user_id)


def lock_application(db: Session, user_id: uuid.UUID, application_id: uuid.UUID) -> Application:
    application = db.scalar(
        _owned(user_id).where(Application.id == application_id).with_for_update()
    )
    if application is None:
        raise ApplicationNotFound
    return application


def _out(application: Application, job: Job) -> ApplicationOut:
    return ApplicationOut(
        id=application.id,
        job_id=job.id,
        title=job.title,
        company=job.company,
        status=application.status,
        missing_fields=application.missing_fields,
        resume_attached=application.resume_attached,
        updated_at=application.updated_at,
    )


def list_applications(
    db: Session, user_id: uuid.UUID, limit: int, offset: int
) -> list[ApplicationOut]:
    rows = db.execute(
        select(Application, Job)
        .join(Job)
        .where(Application.user_id == user_id)
        .order_by(Application.updated_at.desc(), Application.id)
        .limit(limit)
        .offset(offset)
    )
    return [_out(application, job) for application, job in rows]


def get_detail(db: Session, user_id: uuid.UUID, application_id: uuid.UUID) -> ApplicationDetail:
    rows = db.execute(
        select(Application, Job, ApplicationEvent)
        .join(Job, Job.id == Application.job_id)
        .outerjoin(
            ApplicationEvent,
            (ApplicationEvent.application_id == Application.id)
            & (ApplicationEvent.user_id == user_id),
        )
        .where(Application.user_id == user_id, Application.id == application_id)
        .order_by(ApplicationEvent.created_at, ApplicationEvent.id)
    ).all()
    if not rows:
        raise ApplicationNotFound
    application, job, _ = rows[0]
    return ApplicationDetail(
        **_out(application, job).model_dump(),
        events=[ApplicationEventOut.model_validate(event) for _, _, event in rows if event],
    )


def prepare(db: Session, user_id: uuid.UUID, job_id: uuid.UUID) -> ApplicationDetail:
    existing = db.scalar(_owned(user_id).where(Application.job_id == job_id))
    if existing:
        return get_detail(db, user_id, existing.id)
    if get_job(db, user_id, job_id) is None:
        raise ApplicationNotFound

    application_id = db.scalar(
        insert(Application)
        .values(user_id=user_id, job_id=job_id)
        .on_conflict_do_nothing(index_elements=[Application.user_id, Application.job_id])
        .returning(Application.id)
    )
    if application_id is not None:
        db.add(ApplicationEvent(user_id=user_id, application_id=application_id, status="draft"))
        db.commit()
    else:
        existing = db.scalars(_owned(user_id).where(Application.job_id == job_id)).one()
        application_id = existing.id
    return get_detail(db, user_id, application_id)


def _preview(
    db: Session, user_id: uuid.UUID, storage: FileStorage, questions: list[Clarification]
) -> browser.PreviewResult:
    profile = get_profile(db, user_id)
    fields = {
        name: value
        for name in (
            "full_name",
            "email",
            "phone",
            "location",
            "linkedin_url",
            "github_url",
            "website_url",
        )
        if (value := getattr(profile, name))
    }

    document = db.scalar(
        select(Document)
        .where(Document.user_id == user_id, Document.kind == "resume", Document.is_default)
        .order_by(Document.updated_at.desc(), Document.id)
        .limit(1)
    )
    resume = None
    if document:
        try:
            resume = {
                "name": document.filename,
                "mimeType": document.content_type,
                "buffer": storage.get(document.storage_key),
            }
        except FileNotFoundError:
            pass
    if not questions:
        return browser.run_preview(fields, resume)
    prompts = []
    for question in questions:
        if question.status == "approved" and question.approved_answer is not None:
            field_name = f"answer_{question.id.hex}"
            fields[field_name] = question.approved_answer
            prompts.append((field_name, question.question))
    return browser.run_preview(fields, resume, html=preview_with_questions(prompts))


def dry_run(
    db: Session,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    request_id: uuid.UUID,
    storage: FileStorage,
) -> ApplicationDetail:
    application = lock_application(db, user_id, application_id)
    prior = db.scalar(
        select(ApplicationEvent.id).where(
            ApplicationEvent.user_id == user_id,
            ApplicationEvent.application_id == application_id,
            ApplicationEvent.request_id == request_id,
        )
    )
    if prior is None:
        questions = list(
            db.scalars(
                select(Clarification)
                .where(
                    Clarification.user_id == user_id, Clarification.application_id == application_id
                )
                .order_by(Clarification.created_at, Clarification.id)
            )
        )
        if any(question.status == "pending" for question in questions):
            application.status = "awaiting_answers"
        else:
            try:
                result = _preview(db, user_id, storage, questions)
            except (browser.PreviewError, OSError):
                application.status = "preview_failed"
                application.screenshot = None
                application.missing_fields = []
                application.resume_attached = False
            else:
                application.status = "needs_review" if result.missing_fields else "preview_ready"
                application.screenshot = result.screenshot
                application.missing_fields = result.missing_fields
                application.resume_attached = result.resume_attached
        db.add(
            ApplicationEvent(
                user_id=user_id,
                application_id=application_id,
                request_id=request_id,
                status=application.status,
            )
        )
    db.commit()
    return get_detail(db, user_id, application_id)


def get_screenshot(db: Session, user_id: uuid.UUID, application_id: uuid.UUID) -> bytes:
    screenshot = db.scalar(
        select(Application.screenshot).where(
            Application.user_id == user_id, Application.id == application_id
        )
    )
    if screenshot is None:
        raise ApplicationNotFound
    return screenshot
