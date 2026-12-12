"""Task handlers. Each takes the worker context, a DB session and the claimed task.

Rules every handler follows:
* Work only for the task's own user, and re-check the user's pause flag between steps
  (report tasks only read and summarise, so they don't need automation turned on).
* Submit on its own only in Autonomous mode and within the daily limit; otherwise drafts
  stop at the preview and wait for the user's approval (``submit_application``). Targets are
  local copies of the employer's form unless EMPLOYER_SUBMISSION is on (D31, D37).
* Raise ``TaskError`` with a message safe to show; ``retry`` says whether a retry can help.
* Results hold counts and ids only, never profile text, credentials or AI output.
"""

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.application import Application
from app.models.automation import AutomationSettings, TaskRun
from app.models.jobs import Job
from app.models.matching import JobMatch
from app.services.ai.router import AIRouter, AIUnavailableError, NoProviderConfiguredError
from app.services.applications import service as applications
from app.services.applications.ats.targets import AUTONOMOUS_KINDS
from app.services.automation import queue
from app.services.automation import service as automation_service
from app.services.credentials.vault import CredentialVault
from app.services.discovery import service as discovery
from app.services.documents.storage import FileStorage
from app.services.matching import relevance
from app.services.matching import service as matching
from app.services.recruitment import service as recruitment
from app.services.reports import mailer
from app.services.reports import service as reports
from app.services.screening import score as score_rules
from app.services.screening import service as screening


class TaskError(Exception):
    def __init__(self, message: str, *, retry: bool) -> None:
        super().__init__(message)
        self.retry = retry


@dataclass
class WorkerContext:
    settings: Settings
    ai_router: AIRouter
    storage: FileStorage
    discovery_transport: httpx.AsyncBaseTransport | None = None
    vault: CredentialVault | None = None
    email_transport: httpx.BaseTransport | None = None


Handler = Callable[[WorkerContext, Session, TaskRun], dict[str, Any]]


def _settings(db: Session, user_id: uuid.UUID) -> AutomationSettings | None:
    db.expire_all()  # see a pause pressed while this task was running
    return db.scalar(select(AutomationSettings).where(AutomationSettings.user_id == user_id))


def _check_active(db: Session, user_id: uuid.UUID) -> AutomationSettings:
    prefs = _settings(db, user_id)
    if prefs is None or not prefs.enabled:
        raise TaskError("Automation is turned off.", retry=False)
    if prefs.paused:
        raise TaskError("Automation is paused.", retry=False)
    return prefs


def discover(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    _check_active(db, task.user_id)
    fetched = new_jobs = errors = 0
    for source in [s for s in discovery.list_sources(db, task.user_id) if s.enabled]:
        _check_active(db, task.user_id)
        outcome = asyncio.run(discovery.fetch_source(db, source, transport=ctx.discovery_transport))
        fetched += 1
        new_jobs += outcome.new_jobs
        errors += source.last_status == "error"
    queue.enqueue(db, task.user_id, "match", f"match:{task.id}")
    db.commit()
    return {"sources": fetched, "new_jobs": new_jobs, "source_errors": errors}


def _recommended(db: Session, user_id: uuid.UUID, *, eligible_only: bool):
    prefs = discovery.get_preferences(db, user_id)
    threshold = prefs.min_score if prefs else 60
    statuses = ["eligible"] if eligible_only else ["eligible", "needs_review"]
    query = (
        select(JobMatch)
        .join(Job, Job.id == JobMatch.job_id)
        .where(
            JobMatch.user_id == user_id,
            JobMatch.eligibility_status.in_(statuses),
            JobMatch.state != "dismissed",
            Job.status == "open",
            discovery.visible_to(user_id),
        )
        .order_by(JobMatch.score.desc(), JobMatch.id)
    )
    # Applications go to every eligible role in the user's field: when their preferences name
    # title keywords, fitting them is the test and the match score only orders the queue.
    # Without keywords the score threshold stands in for "in my field".
    if not eligible_only:
        return query.where(JobMatch.score >= threshold)
    # Applications go to roles that pass every mandatory requirement *and* score in the
    # apply band (M19). A high score never overrides an eligibility failure.
    now = queue.now()
    query = query.where(JobMatch.relevance == "relevant", *screening.window(prefs, now))
    if prefs is not None:
        query = query.where(*discovery.preference_clauses(prefs, now, keywords=False))
    return query


def _unjudged(db: Session, user_id: uuid.UUID):
    """Borderline roles for an AI score: eligible, in the review band by the rules score,
    with a full posting to read, not yet scored by AI."""
    prefs = discovery.get_preferences(db, user_id)
    now = queue.now()
    return (
        select(JobMatch, Job)
        .join(Job, Job.id == JobMatch.job_id)
        .where(
            JobMatch.user_id == user_id,
            JobMatch.eligibility_status == "eligible",
            JobMatch.state != "dismissed",
            JobMatch.relevance == "review",
            JobMatch.relevance_by == "rules",
            Job.description_status == "fetched",
            discovery.visible_to(user_id),
            *screening.window(prefs, now),
        )
        .order_by(JobMatch.relevance_score.desc(), Job.posted_at.desc(), Job.id)
        .limit(relevance.BATCH)
    )


def _queue_drafts(db: Session, user_id: uuid.UUID, prefs: AutomationSettings) -> int:
    room = prefs.drafts_daily_limit - queue.count_today(db, user_id, "prepare_draft")
    if room <= 0:
        return 0
    has_draft = exists().where(
        Application.user_id == user_id, Application.job_id == JobMatch.job_id
    )
    rows = db.scalars(
        _recommended(db, user_id, eligible_only=True).where(~has_draft).limit(room)
    ).all()
    return sum(
        queue.enqueue(
            db,
            user_id,
            "prepare_draft",
            f"draft:{user_id}:{m.job_id}",
            payload={"job_id": str(m.job_id)},
        )
        for m in rows
    )


def match(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    prefs = _check_active(db, task.user_id)
    updated, total = matching.refresh(db, task.user_id)
    # Full postings for a bounded shortlist, mandatory requirements, relevance scores.
    screened = screening.run(db, task.user_id, transport=ctx.discovery_transport)
    ai_queued = drafts_queued = 0

    if prefs.auto_ai_score:
        room = prefs.ai_daily_limit - queue.count_today(db, task.user_id, "ai_score")
        if room > 0:
            rows = db.scalars(
                _recommended(db, task.user_id, eligible_only=False)
                .where(JobMatch.ai_score.is_(None))
                .limit(room)
            ).all()
            for m in rows:
                # Keyed by the match inputs: rescored only when the profile or job changes.
                key = f"ai:{task.user_id}:{m.job_id}:{m.inputs_hash[:16]}"
                ai_queued += queue.enqueue(
                    db, task.user_id, "ai_score", key, payload={"job_id": str(m.job_id)}
                )

    relevance_queued = False
    if prefs.prepare_drafts:
        drafts_queued = _queue_drafts(db, task.user_id, prefs)
        if db.execute(_unjudged(db, task.user_id).limit(1)).first() is not None:
            # One batch per check: borderline roles get an AI relevance score.
            relevance_queued = queue.enqueue(
                db, task.user_id, "relevance", f"relevance:{task.user_id}:{task.id}"
            )
    db.commit()
    return {
        "matches_updated": updated,
        "visible_jobs": total,
        "ai_scores_queued": ai_queued,
        "drafts_queued": drafts_queued,
        "relevance_queued": relevance_queued,
        **screened,
    }


def judge_relevance(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    """AI relevance scores for borderline roles, then drafts for those now in the apply
    band. Without a working AI provider the rules scores stand."""
    prefs = _check_active(db, task.user_id)
    rows = db.execute(_unjudged(db, task.user_id)).all()
    if not rows:
        return {"checked": 0, "relevant": 0, "by": "none", "drafts_queued": 0}
    jobs = [job for _, job in rows]
    job_prefs = discovery.get_preferences(db, task.user_id)
    targets = list(job_prefs.interests or score_rules.DEFAULT_INTERESTS) + list(
        job_prefs.keywords[:10]
    )
    try:
        routed = asyncio.run(
            ctx.ai_router.run(db, task.user_id, relevance.build_request(jobs, targets))
        )
    except (NoProviderConfiguredError, AIUnavailableError):
        return {"checked": 0, "relevant": 0, "by": "rules", "drafts_queued": 0}
    verdicts = relevance.read_output(routed.result.output, jobs)
    relevant = 0
    for index, (m, _) in enumerate(rows):
        verdict = verdicts.get(index)
        if verdict is None:
            continue
        m.relevance_score, m.relevance_reason = verdict.score, verdict.reason
        m.relevance_by, m.relevance_inputs = "ai", m.inputs_hash
        m.relevance = score_rules.band(
            verdict.score, job_prefs.apply_min_score, job_prefs.review_min_score
        )
        relevant += m.relevance == "relevant"
    db.commit()
    drafts = _queue_drafts(db, task.user_id, prefs) if prefs.prepare_drafts else 0
    db.commit()
    return {"checked": len(verdicts), "relevant": relevant, "by": "ai", "drafts_queued": drafts}


def _job(db: Session, task: TaskRun) -> Job:
    try:
        job_id = uuid.UUID(str(task.payload.get("job_id")))
    except ValueError as exc:
        raise TaskError("This task is missing its job.", retry=False) from exc
    job = discovery.get_job(db, task.user_id, job_id)
    if job is None:
        raise TaskError("The job is no longer visible to you.", retry=False)
    return job


def ai_score(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    _check_active(db, task.user_id)
    job = _job(db, task)
    try:
        m = asyncio.run(matching.ai_score(db, ctx.ai_router, task.user_id, job))
    except NoProviderConfiguredError as exc:
        raise TaskError(str(exc), retry=False) from exc
    except AIUnavailableError as exc:
        outcomes = ", ".join(f"{a.provider.value}: {a.outcome}" for a in exc.attempts)
        # Rate limits and outages may clear; a refusal or missing sign-in won't by itself.
        transient = {"rate_limited", "timeout", "unavailable", "invalid_output"}
        retry = any(a.outcome in transient for a in exc.attempts)
        raise TaskError(f"No AI provider could score this job ({outcomes}).", retry=retry) from exc
    return {"job_id": str(job.id), "score": m.score, "ai_score": m.ai_score}


def _fresh(db: Session, user_id: uuid.UUID, job: Job) -> bool:
    """Open, not reported closed, and posted within the user's apply window."""
    prefs = discovery.get_preferences(db, user_id)
    days = prefs.apply_within_days if prefs is not None else 14
    now = queue.now()
    return (
        job.status == "open"
        and job.description_status != "closed"
        and job.posted_date_confidence == "verified"
        and job.posted_at is not None
        and now - timedelta(days=days) <= job.posted_at <= now
    )


def _draft_answers(ctx: WorkerContext, db: Session, user_id: uuid.UUID, application_id, mode: str):
    """Ask the AI to draft answers for the application's open questions from the user's own
    notes. Drafts are verified quotes (see clarifications.grounding). In Autonomous mode a
    fully grounded draft for a non-sensitive question is approved; otherwise it waits for
    the user. Returns how many were approved."""
    from app.services.clarifications import service as clarifications
    from app.services.clarifications.schemas import ApprovalIn

    pending = clarifications.list_items(
        db, user_id, application_id, pending_only=True, limit=12, offset=0
    )
    approved = 0
    for item in pending:
        if item.sensitive or "\nOptions:" in item.question:
            continue  # choices and sensitive questions always need the user
        try:
            drafted = asyncio.run(
                clarifications.suggest_answer(db, user_id, item.id, ctx.ai_router)
            )
        except clarifications.ClarificationNotFound:
            continue
        if mode == "autonomous" and drafted.reason == "grounded" and drafted.suggestion:
            try:
                clarifications.resolve(
                    db, user_id, item.id, ApprovalIn(answer=drafted.suggestion, category="other")
                )
                approved += 1
            except clarifications.ClarificationConflict:
                continue
    return approved


def prepare_draft(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    prefs = _check_active(db, task.user_id)
    job = _job(db, task)
    if not prefs.prepare_drafts:
        raise TaskError("Automatic draft preparation is turned off.", retry=False)
    if not _fresh(db, task.user_id, job):
        raise TaskError(
            "The posting is closed or wasn't posted within your apply window.", retry=False
        )
    matching.ensure_match(db, task.user_id, job)
    if not db.scalar(_recommended(db, task.user_id, eligible_only=True).where(Job.id == job.id)):
        raise TaskError("The posting no longer matches your application preferences.", retry=False)
    live = ctx.settings.employer_submission
    try:
        detail = applications.prepare(db, task.user_id, job.id)
    except applications.DuplicatePosting as exc:
        # Another list carries the same posting and it already has an application.
        return {
            "job_id": str(job.id),
            "application_id": str(exc.application_id),
            "status": "duplicate",
            "submitted": False,
        }
    # A stable request id per task: a retried task doesn't add a second preview event.
    request_id = uuid.uuid5(uuid.NAMESPACE_URL, f"jobapplier:task:{task.id}")
    detail = applications.dry_run(
        db, task.user_id, detail.id, request_id, ctx.storage, live=live, vault=ctx.vault
    )
    prefs = _check_active(db, task.user_id)  # a pause pressed during the preview stops here
    mode = automation_service.effective_mode(
        prefs, ctx.settings.max_operating_mode.value, live=ctx.settings.employer_submission
    )
    if detail.status == "awaiting_answers" and _draft_answers(
        ctx, db, task.user_id, detail.id, mode
    ):
        again = uuid.uuid5(uuid.NAMESPACE_URL, f"jobapplier:task:{task.id}:answers")
        detail = applications.dry_run(
            db, task.user_id, detail.id, again, ctx.storage, live=live, vault=ctx.vault
        )
    submitted = False
    if detail.status == "preview_ready":
        # Serialize submission reservations so concurrent workers share the same daily cap.
        prefs = automation_service.get_settings(db, task.user_id, lock=True)
    if (
        detail.status == "preview_ready"
        # Autonomous sends only forms JobApplier knows exactly; other sites wait for Submit.
        and detail.ats_kind in AUTONOMOUS_KINDS
        and automation_service.effective_mode(
            prefs, ctx.settings.max_operating_mode.value, live=ctx.settings.employer_submission
        )
        == "autonomous"
        and prefs.enabled
        and not prefs.paused
        and prefs.prepare_drafts
        and db.scalar(_recommended(db, task.user_id, eligible_only=True).where(Job.id == job.id))
        and applications.submissions_today(db, task.user_id) < prefs.submissions_daily_limit
    ):
        submit_id = uuid.uuid5(uuid.NAMESPACE_URL, f"jobapplier:task:{task.id}:submit")
        detail, queued = applications.request_submit(
            db, task.user_id, detail.id, submit_id, by="automation", live=live
        )
        if queued:
            detail = _submit_requested(ctx, db, task.user_id, detail.id, by="automation")
        submitted = detail.status == "submitted"
    return {
        "job_id": str(job.id),
        "application_id": str(detail.id),
        "status": detail.status,
        "submitted": submitted,
    }


def submit_application(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    """A submission the user approved in Review mode (or Autonomous queued). Needs no
    automation switch, but the per-user pause holds it and Dry run mode cancels it."""
    try:
        application_id = uuid.UUID(str(task.payload.get("application_id")))
    except ValueError as exc:
        raise TaskError("This task is missing its application.", retry=False) from exc
    by = "automation" if task.payload.get("by") == "automation" else "user"
    if bool(task.payload.get("live")) != ctx.settings.employer_submission:
        applications.cancel_submit(
            db, task.user_id, application_id, "Submission target changed. Run a new preview."
        )
        raise TaskError("Submission target changed. Run a new preview.", retry=False)
    detail = _submit_requested(ctx, db, task.user_id, application_id, by=by)
    return {"application_id": str(detail.id), "status": detail.status}


def _submit_requested(
    ctx: WorkerContext, db: Session, user_id: uuid.UUID, application_id: uuid.UUID, *, by: str
):
    prefs = _settings(db, user_id)
    if prefs is None or prefs.paused:
        raise TaskError("Automation is paused.", retry=False)
    mode = automation_service.effective_mode(
        prefs, ctx.settings.max_operating_mode.value, live=ctx.settings.employer_submission
    )
    if mode == "dry_run":
        applications.cancel_submit(
            db, user_id, application_id, "Not submitted: you switched to Dry run mode."
        )
        raise TaskError("You're in Dry run mode, so nothing was submitted.", retry=False)
    if by == "automation" and (
        mode != "autonomous" or not prefs.enabled or not prefs.prepare_drafts
    ):
        applications.cancel_submit(
            db, user_id, application_id, "Automatic submission was turned off. Review this draft."
        )
        return applications.get_detail(db, user_id, application_id)
    try:
        return applications.perform_submit(
            db,
            user_id,
            application_id,
            ctx.storage,
            ctx.vault,
            live=ctx.settings.employer_submission,
            by=by,
        )
    except applications.ApplicationNotFound as exc:
        raise TaskError("The application no longer exists.", retry=False) from exc


def _when(task: TaskRun, field: str) -> datetime:
    try:
        return datetime.fromisoformat(str(task.payload.get(field)))
    except ValueError as exc:
        raise TaskError("This report task is missing its period.", retry=False) from exc


def _deliver(ctx: WorkerContext, db: Session, report) -> None:
    try:
        reports.deliver(db, ctx.settings, report)
    except mailer.MailError as exc:
        # The report stays readable in the app; a retry tries the mail server again.
        raise TaskError(str(exc), retry=True) from exc


def daily_report(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    start = _when(task, "period_start") if "period_start" in task.payload else None
    report = reports.generate_daily(
        db, ctx.settings, task.user_id, _when(task, "period_end"), period_start=start
    )
    _deliver(ctx, db, report)
    return {"report_id": str(report.id), "delivery": report.delivery}


def urgent_alert(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    report = reports.generate_urgent(
        db,
        ctx.settings,
        task.user_id,
        _when(task, "since"),
        _when(task, "until"),
        key=f"urgent:{task.idempotency_key}",
    )
    if report is None:
        return {"report_id": None, "delivery": "skipped"}
    _deliver(ctx, db, report)
    return {"report_id": str(report.id), "delivery": report.delivery}


def email_sync(ctx: WorkerContext, db: Session, task: TaskRun) -> dict[str, Any]:
    """Read recent recruitment mail from tracked mailboxes. Needs no automation switch,
    but the per-user pause holds it like any other background work."""
    if ctx.vault is None:
        raise TaskError("The credential vault isn't available to the worker.", retry=False)
    with httpx.Client(
        transport=ctx.email_transport, timeout=15.0, follow_redirects=False
    ) as client:
        result = recruitment.sync_user(db, ctx.vault, client, task.user_id)
    if result.errors and not result.fetched:
        raise TaskError("; ".join(result.errors)[:300], retry=True)
    return result.as_dict()


HANDLERS: dict[str, Handler] = {
    "discover": discover,
    "match": match,
    "ai_score": ai_score,
    "relevance": judge_relevance,
    "prepare_draft": prepare_draft,
    "submit_application": submit_application,
    "daily_report": daily_report,
    "urgent_alert": urgent_alert,
    "email_sync": email_sync,
}
