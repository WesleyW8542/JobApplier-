"""Application states and the one place they change.

Every status change goes through ``move``: it refuses a transition the table doesn't allow
and records the change in the application's history. Submission has two in-flight states,
each committed before the step it guards, so a crash or a retried task can always tell
whether Submit was pressed:

    submitting  approved, waiting for the worker
    filling     the worker is filling the form; Submit not pressed yet
    confirming  Submit was pressed; waiting for the employer's confirmation

An application found in ``confirming`` by anyone but the run that set it may have been sent,
so it becomes ``submission_unverified`` and is never retried on its own: the user says what
happened, or a confirmation email does.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.application import Application, ApplicationEvent
from app.models.base import utcnow


class Status(StrEnum):
    DRAFT = "draft"
    AWAITING_ANSWERS = "awaiting_answers"
    READY_TO_RESUME = "ready_to_resume"
    NEEDS_REVIEW = "needs_review"
    PREVIEW_READY = "preview_ready"
    PREVIEW_FAILED = "preview_failed"
    NEEDS_ACTION = "needs_action"
    MANUAL_ONLY = "manual_only"
    SUBMITTING = "submitting"
    FILLING = "filling"
    CONFIRMING = "confirming"
    SUBMITTED = "submitted"
    SUBMISSION_UNVERIFIED = "submission_unverified"
    SUBMIT_FAILED = "submit_failed"


# States where nothing was sent and the user (or automation) may run a new preview.
EDITABLE = frozenset(
    {
        Status.DRAFT,
        Status.AWAITING_ANSWERS,
        Status.READY_TO_RESUME,
        Status.NEEDS_REVIEW,
        Status.PREVIEW_READY,
        Status.PREVIEW_FAILED,
        Status.NEEDS_ACTION,
        Status.MANUAL_ONLY,
        Status.SUBMIT_FAILED,
    }
)
# A browser run holds the application: nothing else may change or delete it.
IN_FLIGHT = frozenset({Status.FILLING, Status.CONFIRMING})
# May have reached the employer: never deleted, re-previewed or retried automatically.
MAYBE_SENT = frozenset({Status.CONFIRMING, Status.SUBMITTED, Status.SUBMISSION_UNVERIFIED})
LOCKED = IN_FLIGHT | MAYBE_SENT

ALLOWED: dict[Status, frozenset[Status]] = {
    **{s: EDITABLE for s in EDITABLE},
    Status.PREVIEW_READY: EDITABLE | {Status.SUBMITTING},
    Status.SUBMITTING: EDITABLE | {Status.FILLING},
    # Submit not pressed: the run can still stop at a question, a changed form or an error.
    Status.FILLING: EDITABLE | {Status.CONFIRMING},
    # Submit pressed. submit_failed only for a practice form, where nothing leaves the machine.
    Status.CONFIRMING: frozenset(
        {Status.SUBMITTED, Status.SUBMISSION_UNVERIFIED, Status.SUBMIT_FAILED}
    ),
    # The user checked: it arrived, or it didn't and a new preview may start.
    Status.SUBMISSION_UNVERIFIED: frozenset({Status.SUBMITTED, Status.DRAFT}),
    Status.SUBMITTED: frozenset(),
}

# The pipeline stages a user sees, one per status. Before an application exists, a job's
# stage comes from screening: discovered, screening, eligible or rejected.
STAGES: dict[Status, str] = {
    Status.DRAFT: "queued",
    Status.AWAITING_ANSWERS: "action_required",
    Status.READY_TO_RESUME: "queued",
    Status.NEEDS_REVIEW: "action_required",
    Status.PREVIEW_READY: "ready_to_submit",
    Status.PREVIEW_FAILED: "failed",
    Status.NEEDS_ACTION: "action_required",
    Status.MANUAL_ONLY: "action_required",
    Status.SUBMITTING: "submitting",
    Status.FILLING: "completing_form",
    Status.CONFIRMING: "submitting",
    Status.SUBMITTED: "submitted",
    Status.SUBMISSION_UNVERIFIED: "submission_unverified",
    Status.SUBMIT_FAILED: "failed",
}
_SIGN_IN = {"sign_in", "verify_email"}


def stage(status: str, action_reason: str | None = None) -> str:
    if status == Status.NEEDS_ACTION and action_reason in _SIGN_IN:
        return "authentication_required"
    return STAGES.get(Status(status), "action_required")


class IllegalTransition(Exception):
    """A bug, or a run that lost a race: the application had moved on."""

    def __init__(self, current: str, to: str) -> None:
        super().__init__(f"An application can't go from {current} to {to}.")
        self.current, self.to = current, to


_KEEP = object()
_PENDING = "application_events"  # db.info key: events recorded in this transaction


def move(
    db: Session,
    application: Application,
    to: Status | str,
    *,
    detail: str | None | object = _KEEP,
    request_id: uuid.UUID | None = None,
) -> None:
    """Change the status if the table allows it, and record the change. ``detail`` replaces
    the message shown with it; leave it out to keep the current one."""
    target, current = Status(to), Status(application.status)
    if target != current and target not in ALLOWED[current]:
        raise IllegalTransition(current, target)
    application.status = target.value
    if detail is not _KEEP:
        application.status_detail = str(detail)[:300] if detail else None
    if target != current or request_id is not None:
        _record(db, application, request_id)


def stamp(db: Session, application: Application, request_id: uuid.UUID) -> None:
    """Tie ``request_id`` to the application's history so a replayed request is recognised.
    Reuses the event this transaction just recorded instead of adding a second one."""
    event = db.info.get(_PENDING, {}).pop(application.id, None)
    if (
        event is not None
        and event in db.new
        and event.request_id is None
        and event.status == application.status
    ):
        event.request_id = request_id
    else:
        _record(db, application, request_id)


def _record(db: Session, application: Application, request_id: uuid.UUID | None) -> None:
    event = ApplicationEvent(
        user_id=application.user_id,
        application_id=application.id,
        request_id=request_id,
        status=application.status,
    )
    db.add(event)
    db.info.setdefault(_PENDING, {})[application.id] = event


def mark_submitted(
    db: Session,
    application: Application,
    *,
    evidence: str,
    by: str | None = None,
    target: str | None = None,
    at: datetime | None = None,
) -> None:
    """Submitted, with what showed it: the employer's confirmation page, a confirmation
    email, or the user's word. Without evidence nothing is marked submitted."""
    if not evidence.strip():
        raise ValueError("A submission needs confirmation evidence.")
    move(db, application, Status.SUBMITTED, detail=None)
    application.confirmation_evidence = evidence[:300]
    application.action_reason = None
    application.missing_fields = []
    application.submitted_at = application.submitted_at or at or utcnow()
    application.submitted_by = application.submitted_by or by
    application.submission_target = application.submission_target or target


def pressed_at(db: Session, application: Application) -> datetime | None:
    """When Submit was last pressed: the latest ``confirming`` event."""
    return db.scalar(
        select(ApplicationEvent.created_at)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.status == Status.CONFIRMING,
        )
        .order_by(ApplicationEvent.created_at.desc())
        .limit(1)
    )
