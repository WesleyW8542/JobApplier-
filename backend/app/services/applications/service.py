"""Persist application drafts and run a private, local browser preview."""

import uuid

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.application import Application, ApplicationEvent
from app.models.automation import TaskRun
from app.models.base import utcnow
from app.models.clarification import Clarification
from app.models.jobs import Job
from app.services.applications import runner, states
from app.services.applications.ats import targets
from app.services.applications.schemas import ApplicationDetail, ApplicationEventOut, ApplicationOut
from app.services.applications.states import Status
from app.services.credentials.vault import CredentialVault
from app.services.discovery.service import get_job
from app.services.documents.storage import FileStorage


class ApplicationNotFound(Exception):
    pass


class AlreadySent(Exception):
    """The application is being sent or was sent: it can't be dismissed."""


class NotReadyToSubmit(Exception):
    """Safe to show: why this application can't be submitted yet."""


class DuplicatePosting(Exception):
    """Another job row lists the same posting, and it already has an application."""

    def __init__(self, application_id: uuid.UUID, company: str, title: str) -> None:
        super().__init__(f"You already have an application for this posting: {company}, {title}.")
        self.application_id = application_id


class NotUnverified(Exception):
    """Only a submission whose outcome is unknown can be resolved by the user."""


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
        recruitment_status=application.recruitment_status,
        submitted_at=application.submitted_at,
        submitted_by=application.submitted_by,
        submission_target=application.submission_target,
        confirmation_ref=application.confirmation_ref,
        ats_kind=application.ats_kind,
        status_detail=application.status_detail,
        action_reason=application.action_reason,
        application_url=job.application_url,
        stage=states.stage(application.status, application.action_reason),
        confirmation_evidence=application.confirmation_evidence,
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
        live_preview_ready=application.live_preview_signature is not None,
        form_summary=application.form_summary or [],
        events=[ApplicationEventOut.model_validate(event) for _, _, event in rows if event],
    )


def _same_posting(db: Session, user_id: uuid.UUID, key: str | None, job_id: uuid.UUID):
    if key is None:
        return None
    return db.execute(
        select(Application.id, Job.company, Job.title)
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Application.posting_key == key,
            Application.job_id != job_id,
        )
    ).first()


def prepare(db: Session, user_id: uuid.UUID, job_id: uuid.UUID) -> ApplicationDetail:
    """The application for a job, created as a draft. The same posting reached through
    another job row (two lists, two locations of one requisition) is refused."""
    existing = db.scalar(_owned(user_id).where(Application.job_id == job_id))
    if existing:
        return get_detail(db, user_id, existing.id)
    job = get_job(db, user_id, job_id)
    if job is None:
        raise ApplicationNotFound
    key = targets.posting_key(job.application_url)
    if other := _same_posting(db, user_id, key, job_id):
        raise DuplicatePosting(other.id, other.company, other.title)

    # Any unique conflict (same job, or the same posting from a concurrent request) is a no-op.
    application_id = db.scalar(
        insert(Application)
        .values(user_id=user_id, job_id=job_id, posting_key=key)
        .on_conflict_do_nothing()
        .returning(Application.id)
    )
    if application_id is not None:
        db.add(ApplicationEvent(user_id=user_id, application_id=application_id, status="draft"))
        db.commit()
        return get_detail(db, user_id, application_id)
    db.rollback()
    existing = db.scalar(_owned(user_id).where(Application.job_id == job_id))
    if existing is not None:
        return get_detail(db, user_id, existing.id)
    other = _same_posting(db, user_id, key, job_id)
    raise DuplicatePosting(other.id, other.company, other.title)


def _pending_questions(db: Session, user_id: uuid.UUID, application_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(Clarification.id)
            .where(
                Clarification.user_id == user_id,
                Clarification.application_id == application_id,
                Clarification.status == "pending",
            )
            .limit(1)
        )
        is not None
    )


def _replayed(db: Session, user_id: uuid.UUID, application_id: uuid.UUID, request_id) -> bool:
    return (
        db.scalar(
            select(ApplicationEvent.id).where(
                ApplicationEvent.user_id == user_id,
                ApplicationEvent.application_id == application_id,
                ApplicationEvent.request_id == request_id,
            )
        )
        is not None
    )


_MANUAL = (
    "This link goes to a job board, not the employer's own site. Open it and apply on the "
    "employer's page."
)


def _target(url: str | None, live: bool) -> targets.Target | None:
    """The system to fill. Any employer's own site counts only for live runs: there's no
    practice copy of an arbitrary site."""
    return targets.detect(url) or (targets.detect_site(url) if live else None)


def dry_run(
    db: Session,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    request_id: uuid.UUID,
    storage: FileStorage,
    *,
    live: bool = False,
    vault: CredentialVault | None = None,
) -> ApplicationDetail:
    """Open the employer's form, fill what confirmed data allows and stop before submitting.
    Questions only the user can answer go to their inbox. ``live`` is the server's
    EMPLOYER_SUBMISSION switch: off, the form is a local copy and nothing leaves the machine."""
    application = lock_application(db, user_id, application_id)
    # Never re-run one a browser is working on, or one that was (or may have been) sent.
    if application.submitted_at is not None or application.status in states.LOCKED:
        db.commit()
        return get_detail(db, user_id, application_id)
    if not _replayed(db, user_id, application_id, request_id):
        job = db.get(Job, application.job_id)
        target = _target(job.application_url, live)
        if _pending_questions(db, user_id, application_id):
            states.move(db, application, Status.AWAITING_ANSWERS)
        elif target is None:
            states.move(db, application, Status.MANUAL_ONLY, detail=_MANUAL)
        else:
            runner.preview(db, user_id, application, job, target, storage, live=live, vault=vault)
        states.stamp(db, application, request_id)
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


def request_submit(
    db: Session,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    request_id: uuid.UUID,
    *,
    by: str,
    live: bool = False,
) -> tuple[ApplicationDetail, bool]:
    """Approve a reviewed preview for submission. The background worker submits it.
    Returns the detail and whether a new submission was queued. Callers check the user's
    mode and daily limit first; a replayed request id or a submitted application never
    queues twice."""
    application = lock_application(db, user_id, application_id)
    if (
        _replayed(db, user_id, application_id, request_id)
        or application.submitted_at is not None
        or application.status == Status.SUBMITTING
        or application.status in states.LOCKED
    ):
        db.commit()
        return get_detail(db, user_id, application_id), False
    if application.status != Status.PREVIEW_READY or application.missing_fields:
        db.rollback()
        raise NotReadyToSubmit("Run the preview and fix missing fields before submitting.")
    if live != (application.live_preview_signature is not None):
        db.rollback()
        raise NotReadyToSubmit("Run a new preview for the current submission target first.")
    if _pending_questions(db, user_id, application_id):
        db.rollback()
        raise NotReadyToSubmit("Answer the pending questions first.")
    # This event counts toward the daily submission limit, attempt or not.
    states.move(db, application, Status.SUBMITTING, detail=None, request_id=request_id)
    from app.services.automation import queue

    queue.enqueue(
        db,
        user_id,
        "submit_application",
        f"submit:{application_id}:{request_id}",
        payload={"application_id": str(application_id), "by": by, "live": live},
    )
    db.commit()
    return get_detail(db, user_id, application_id), True


def perform_submit(
    db: Session,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    storage: FileStorage,
    vault: CredentialVault | None,
    *,
    live: bool,
    by: str,
) -> ApplicationDetail:
    """Fill the employer's form again from confirmed data and press its submit button.
    Runs only for an application waiting in ``submitting``.

    Each step is committed before the next: ``filling`` before the browser opens and
    ``confirming`` just before Submit is pressed. A retried task (the worker died, a lease
    ran out) finds one of them and never presses Submit a second time."""
    application = lock_application(db, user_id, application_id)
    if application.status == Status.FILLING:
        # An earlier run stopped before pressing Submit. Safe, but let the user decide.
        states.move(
            db,
            application,
            Status.PREVIEW_READY,
            detail="The last attempt stopped before pressing Submit. Submit again when ready.",
        )
        db.commit()
        return get_detail(db, user_id, application_id)
    if application.status == Status.CONFIRMING:
        # An earlier run pressed Submit and never recorded what happened.
        states.move(db, application, Status.SUBMISSION_UNVERIFIED, detail=runner.UNVERIFIED)
        application.action_reason = "unconfirmed"
        application.submitted_by = by
        application.submission_target = "employer" if live else "practice"
        db.commit()
        return get_detail(db, user_id, application_id)
    if application.status != Status.SUBMITTING:
        db.commit()
        return get_detail(db, user_id, application_id)
    if live != (application.live_preview_signature is not None):
        cancel_submit(db, user_id, application_id, "Submission target changed. Run a new preview.")
        return get_detail(db, user_id, application_id)
    job = db.get(Job, application.job_id)
    target = _target(job.application_url, live)
    if target is None:
        states.move(db, application, Status.MANUAL_ONLY, detail=_MANUAL)
    elif _pending_questions(db, user_id, application_id):
        states.move(db, application, Status.AWAITING_ANSWERS)
    else:
        states.move(db, application, Status.FILLING, detail=None)
        db.commit()  # from here the row is held by its status, not a lock

        def pressing() -> None:
            # Compare-and-set: only the run that set ``filling`` may press Submit.
            db.flush()
            db.refresh(application, with_for_update=True)
            states.move(db, application, Status.CONFIRMING)
            db.commit()

        runner.submit(
            db,
            user_id,
            application,
            job,
            target,
            storage,
            vault,
            live=live,
            by=by,
            pressing=pressing,
        )
    db.commit()
    return get_detail(db, user_id, application_id)


def cancel_submit(db: Session, user_id: uuid.UUID, application_id: uuid.UUID, reason: str) -> None:
    """Return a queued submission to the reviewed preview, e.g. after a switch to Dry run."""
    try:
        application = lock_application(db, user_id, application_id)
    except ApplicationNotFound:
        return
    if application.status == Status.SUBMITTING:
        states.move(db, application, Status.PREVIEW_READY, detail=reason)
    db.commit()


def dismiss(db: Session, user_id: uuid.UUID, application_id: uuid.UUID) -> None:
    """Not for me: delete an unsent application and dismiss its job, so automation
    neither finishes this one nor prepares it again."""
    from app.services.matching import service as matching  # matching doesn't import us
    from app.services.matching.schemas import MatchState

    application = lock_application(db, user_id, application_id)
    if application.status == Status.SUBMITTING or application.status in states.LOCKED:
        raise AlreadySent
    job = db.get(Job, application.job_id)
    if job is not None:
        match = matching.ensure_match(db, user_id, job)
        match.state = MatchState.dismissed.value
    db.execute(
        update(TaskRun)
        .where(
            TaskRun.user_id == user_id,
            TaskRun.state == "queued",
            or_(
                TaskRun.payload["application_id"].astext == str(application_id),
                TaskRun.payload["job_id"].astext == str(application.job_id),
            ),
        )
        .values(state="cancelled", finished_at=utcnow(), last_error="Dismissed by the user.")
    )
    db.delete(application)
    db.commit()


def resolve_unverified(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, *, arrived: bool
) -> ApplicationDetail:
    """The user checked an unconfirmed submission: it arrived (submitted, on their word),
    or it didn't (back to a draft that needs a new preview before anything is sent)."""
    application = lock_application(db, user_id, application_id)
    if application.status != Status.SUBMISSION_UNVERIFIED:
        db.rollback()
        raise NotUnverified
    if arrived:
        states.mark_submitted(
            db,
            application,
            evidence="You confirmed the employer received it.",
        )
    else:
        states.move(
            db,
            application,
            Status.DRAFT,
            detail="You said the employer didn't receive it. Run a new preview to apply.",
        )
        application.action_reason = None
        application.live_preview_signature = None
        application.submitted_at = application.submitted_by = None
        application.submission_target = application.confirmation_ref = None
    db.commit()
    return get_detail(db, user_id, application_id)


def submissions_today(db: Session, user_id: uuid.UUID) -> int:
    """Submissions started since midnight UTC (each starts with one ``submitting`` event),
    counted from the append-only history. A failed attempt still counts."""
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.scalar(
            select(func.count())
            .select_from(ApplicationEvent)
            .where(
                ApplicationEvent.user_id == user_id,
                ApplicationEvent.status == "submitting",
                ApplicationEvent.created_at >= start,
            )
        )
        or 0
    )
