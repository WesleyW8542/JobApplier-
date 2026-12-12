"""Run one application through its employer's system: build the answer facts, drive the
browser, then record what happened (questions for the user, a screenshot, a submission).

Callers hold the application row lock and commit afterwards. Nothing here sends profile
text to an AI model: answers come from confirmed data (see ``ats.planning``).
"""

import hashlib
import json
import secrets
import uuid
from collections.abc import Callable
from datetime import date

from playwright.sync_api import FilePayload
from pydantic import SecretStr
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.clarification import Clarification
from app.models.document import Document
from app.models.jobs import Job
from app.models.knowledge import Answer
from app.services.applications import states
from app.services.applications.ats import engine
from app.services.applications.ats.planning import (
    Facts,
    Planned,
    clean_label,
    normalize,
    question_text,
)
from app.services.applications.ats.planning import plan as plan_answers
from app.services.applications.ats.targets import Target
from app.services.applications.states import Status
from app.services.clarifications import salary
from app.services.credentials.vault import CredentialVault, VaultUnavailable
from app.services.discovery.places import US_STATES
from app.services.documents.storage import FileStorage
from app.services.profile.service import get_profile

_MAX_LIBRARY = 500


def _upload(
    db: Session, user_id: uuid.UUID, storage: FileStorage, kind: str = "resume"
) -> FilePayload | None:
    """The user's default upload of a kind (resume or transcript), ready to attach."""
    document = db.scalar(
        select(Document)
        .where(Document.user_id == user_id, Document.kind == kind, Document.is_default)
        .order_by(Document.updated_at.desc(), Document.id)
        .limit(1)
    )
    if document is None:
        return None
    try:
        return {
            "name": document.filename,
            "mimeType": document.content_type,
            "buffer": storage.get(document.storage_key),
        }
    except FileNotFoundError:
        return None


def _in_us(location: str | None) -> bool:
    if not location:
        return False
    tail = location.rsplit(",", 1)[-1].strip().casefold()
    states = {name.casefold() for name in US_STATES} | {c.casefold() for c in US_STATES.values()}
    return tail in states | {"usa", "us", "united states"}


def facts_for(
    db: Session,
    user_id: uuid.UUID,
    application: Application,
    job: Job,
    resume_name: str | None,
    transcript_name: str | None = None,
) -> Facts:
    profile = get_profile(db, user_id)
    this_month = date.today().strftime("%Y-%m")
    education = sorted(profile.education, key=lambda e: e.end_date or "9999-99", reverse=True)
    school = education[0] if education else None
    current_job = next((e for e in profile.experiences if e.end_date is None), None)
    studying = school if school and (school.end_date or "9999-99") >= this_month else None

    answers: dict[str, str] = {}
    library = db.scalars(
        select(Answer)
        .where(
            Answer.user_id == user_id,
            or_(Answer.company.is_(None), Answer.company == job.company),
        )
        .order_by(Answer.updated_at)
        .limit(_MAX_LIBRARY)
    )
    for saved in library:
        answers[normalize(saved.question)] = saved.answer
    approved = db.scalars(
        select(Clarification).where(
            Clarification.user_id == user_id,
            Clarification.application_id == application.id,
            Clarification.status == "approved",
        )
    )
    for item in approved:  # this application's own answers win over the library
        if item.approved_answer is not None:
            answers[normalize(item.question)] = item.approved_answer

    def salary_answer() -> str | None:
        drafted = salary.suggest(job, profile)
        return drafted[0] if drafted else None

    return Facts(
        full_name=profile.full_name,
        email=profile.email,
        phone=profile.phone,
        location=profile.location,
        linkedin_url=profile.linkedin_url,
        github_url=profile.github_url,
        website_url=profile.website_url,
        work_authorization=profile.work_authorization,
        requires_sponsorship=profile.requires_sponsorship,
        availability=profile.availability,
        school=school.school if school else None,
        degree=school.degree if school else None,
        field_of_study=school.field_of_study if school else None,
        graduation=school.end_date if school else None,
        gpa=school.gpa if school else None,
        # A student's current organisation is their school.
        current_company=(current_job.company if current_job else None)
        or (studying.school if studying else None),
        current_title=current_job.title if current_job else None,
        country="United States" if _in_us(profile.location) else None,
        resume_name=resume_name,
        transcript_name=transcript_name,
        answers=answers,
        salary=salary_answer,
    )


def _summary(planned: list[Planned]) -> list[dict[str, str]]:
    rows = []
    for entry in planned:
        if entry.source == "skip":
            continue
        rows.append(
            {
                "label": clean_label(entry.question.label)[:200] or "Unlabelled question",
                "answer": entry.shown[:300] if not entry.missing else "",
                "source": entry.source,
            }
        )
    return rows[:80]


def _account_provider(
    db: Session, vault: CredentialVault | None, user_id: uuid.UUID, job: Job
) -> engine.Accounts:
    """Employer-site logins from the vault. A site without a saved login gets a new one
    with the user's email and their shared employer-site password (the user chose one
    password for every site; it is shown on the Accounts page behind a password check)."""
    from app.services.applications import verification_mail
    from app.services.credentials import service as credentials
    from app.services.credentials.schemas import AccountIn

    def login(host: str) -> engine.Login:
        if vault is None:
            raise engine.EngineError("The credential vault isn't available.")
        email = get_profile(db, user_id).email
        if not email:
            raise engine.EngineError("Add your email to the profile: employer accounts use it.")
        try:
            for account in credentials.list_accounts(db, user_id):
                if account.domain == host and account.status in {"active", "needs_verification"}:
                    saved = credentials.open_for_portal(db, vault, user_id, account.id, domain=host)
                    return engine.Login(saved.username, saved.password, new=False)
            password = credentials.shared_password(db, vault, user_id, email)
            account = credentials.create_account(
                db,
                vault,
                user_id,
                AccountIn(
                    domain=host,
                    company=job.company[:200],
                    username=email,
                    password=SecretStr(password),
                ),
                status="needs_verification",
            )
            return engine.Login(email, password, new=True)
        except (VaultUnavailable, credentials.AccountConflict) as exc:
            raise engine.EngineError(
                "JobApplier couldn't open or save this employer's login in your vault."
            ) from exc

    def verification(sites: frozenset[str], since) -> engine.Verification | None:
        if vault is None:
            return None
        return verification_mail.find(db, vault, user_id, sites, since)

    def signed_in(host: str) -> None:
        _activate_account(db, user_id, host)
        db.commit()

    return engine.Accounts(login=login, verification=verification, signed_in=signed_in)


def _record(
    db: Session,
    user_id: uuid.UUID,
    application: Application,
    job: Job,
    result: engine.FormRun,
) -> None:
    """Store a run that stopped before submitting: questions, missing fields, screenshot."""
    from app.services.clarifications.service import ClarificationConflict, ask

    profile_gaps: list[str] = []
    asked = False
    for entry in result.missing:
        if entry.fix == "question":
            try:
                item, _ = ask(db, user_id, application, job, question_text(entry.question))
            except ClarificationConflict:
                profile_gaps.append(clean_label(entry.question.label))
                continue
            if item.status == "pending":
                asked = True
            elif item.status == "skipped":
                profile_gaps.append(f"{clean_label(entry.question.label)} (skipped)")
            else:  # approved, but the answer fits none of the form's choices
                profile_gaps.append(f"{clean_label(entry.question.label)} (answer doesn't fit)")
        else:
            label = clean_label(entry.question.label) or "Unlabelled question"
            profile_gaps.append(f"{label} (couldn't select)" if entry.fix == "fill" else label)

    application.screenshot = result.screenshot
    application.form_summary = _summary(result.planned)
    application.missing_fields = list(dict.fromkeys(profile_gaps))[:30]
    application.resume_attached = any(p.source == "file" for p in result.planned)
    application.action_reason = None
    if asked:
        states.move(
            db,
            application,
            Status.AWAITING_ANSWERS,
            detail="The form has questions only you can answer.",
        )
    elif profile_gaps:
        states.move(
            db,
            application,
            Status.NEEDS_REVIEW,
            detail="Fill the missing fields in your profile, then run again.",
        )
    else:
        states.move(
            db,
            application,
            Status.PREVIEW_READY,
            detail=(
                "Workday shows its questions only after signing in, so JobApplier answers "
                "them when it submits."
                if result.note == "sign_in_first"
                else None
            ),
        )


def _needs_human(db: Session, application: Application, exc: engine.NeedsHuman) -> None:
    states.move(db, application, Status.NEEDS_ACTION, detail=str(exc))
    application.action_reason = exc.reason
    if exc.screenshot:
        application.screenshot = exc.screenshot


UNVERIFIED = (
    "JobApplier pressed Submit, but the employer didn't confirm it. Check your email or the "
    "employer's site, then tell JobApplier whether it arrived. It won't be sent again on its own."
)


def _after_press_failure(
    db: Session, application: Application, exc: Exception, *, live: bool
) -> None:
    """Submit was pressed and the run didn't see a confirmation. A practice form can simply
    fail; an employer's may have received it, so it waits for the user's word."""
    if not live:
        states.move(db, application, Status.SUBMIT_FAILED, detail=str(exc))
        return
    message = str(exc) if getattr(exc, "reason", None) == "unconfirmed" else UNVERIFIED
    states.move(db, application, Status.SUBMISSION_UNVERIFIED, detail=message)
    application.action_reason = "unconfirmed"
    screenshot = getattr(exc, "screenshot", None)
    if screenshot:
        application.screenshot = screenshot


def _preview_signature(
    target: Target,
    plan: list[Planned],
    resume: FilePayload | None,
    transcript: FilePayload | None = None,
) -> str:
    """What the user reviewed: a changed form, answer or attached file needs a new preview."""

    def digest(upload: FilePayload | None, kind: str) -> str | None:
        used = any(e.source == "file" and e.value == kind for e in plan)
        return hashlib.sha256(upload["buffer"]).hexdigest() if upload and used else None

    data = [
        target.apply_url,
        digest(resume, "resume"),
        # Only when attached: adding a transcript doesn't void previews that never used it.
        *([used] if (used := digest(transcript, "transcript")) else []),
        [[p.question.key, p.question.kind, p.question.required, p.source, p.value] for p in plan],
    ]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def preview(
    db: Session,
    user_id: uuid.UUID,
    application: Application,
    job: Job,
    target: Target,
    storage: FileStorage,
    *,
    live: bool,
    vault: CredentialVault | None = None,
) -> None:
    resume = _upload(db, user_id, storage, "resume")
    transcript = _upload(db, user_id, storage, "transcript")
    facts = facts_for(
        db,
        user_id,
        application,
        job,
        resume["name"] if resume else None,
        transcript["name"] if transcript else None,
    )
    application.ats_kind = target.kind
    application.live_preview_signature = None
    # Live Workday and employer-site previews sign in (or create the account) to see the form.
    account = (
        _account_provider(db, vault, user_id, job)
        if live and target.kind in {"workday", "site"}
        else None
    )
    try:
        result = engine.run(
            target,
            lambda qs: plan_answers(qs, facts),
            resume,
            submit=False,
            live=live,
            account=account,
            transcript=transcript,
        )
    except engine.NeedsHuman as exc:
        _needs_human(db, application, exc)
        return
    except engine.EngineError as exc:
        states.move(db, application, Status.PREVIEW_FAILED, detail=str(exc))
        application.screenshot = None
        application.missing_fields = []
        application.resume_attached = False
        return
    _record(db, user_id, application, job, result)
    if live and application.status == "preview_ready":
        application.live_preview_signature = _preview_signature(
            target, result.planned, resume, transcript
        )


def submit(
    db: Session,
    user_id: uuid.UUID,
    application: Application,
    job: Job,
    target: Target,
    storage: FileStorage,
    vault: CredentialVault | None,
    *,
    live: bool,
    by: str,
    pressing: Callable[[], None] | None = None,
) -> None:
    """Fill the form and press Submit. ``pressing`` records, durably, that Submit is about
    to be pressed; from then on a failure means the outcome is unknown, not a failure."""
    resume = _upload(db, user_id, storage, "resume")
    transcript = _upload(db, user_id, storage, "transcript")
    facts = facts_for(
        db,
        user_id,
        application,
        job,
        resume["name"] if resume else None,
        transcript["name"] if transcript else None,
    )
    application.ats_kind = target.kind
    account = (
        _account_provider(db, vault, user_id, job) if target.kind in {"workday", "site"} else None
    )
    try:
        result = engine.run(
            target,
            lambda qs: plan_answers(qs, facts),
            resume,
            submit=True,
            live=live,
            account=account,
            confirm_plan=(
                lambda plan: (
                    _preview_signature(target, plan, resume, transcript)
                    == application.live_preview_signature
                )
            )
            if live
            else None,
            transcript=transcript,
            pressing=pressing,
        )
    except (engine.NeedsHuman, engine.EngineError) as exc:
        if application.status == Status.CONFIRMING:
            application.submitted_by = by
            application.submission_target = "employer" if live else "practice"
            _after_press_failure(db, application, exc, live=live)
        elif isinstance(exc, engine.NeedsHuman):
            _needs_human(db, application, exc)
        else:
            states.move(db, application, Status.SUBMIT_FAILED, detail=str(exc))
        return
    if not result.submitted:
        _record(db, user_id, application, job, result)
        application.live_preview_signature = None
        if live and application.status == "preview_ready":
            application.live_preview_signature = _preview_signature(
                target, result.planned, resume, transcript
            )
            application.status_detail = (
                "The employer form or answers changed. Review the updated preview."
            )
        return
    states.mark_submitted(
        db,
        application,
        evidence=f"The employer's page said: {(result.confirmation or '').strip()[:200]!r}",
        by=by,
        target="employer" if live else "practice",
    )
    application.screenshot = result.screenshot
    application.form_summary = _summary(result.planned)
    prefix = "SENT" if live else "PRACTICE"
    application.confirmation_ref = f"{prefix}-{secrets.token_hex(5).upper()}"


def _activate_account(db: Session, user_id: uuid.UUID, host: str) -> None:
    from app.models.credential import CareerAccount

    account = db.scalar(
        select(CareerAccount).where(
            CareerAccount.user_id == user_id,
            CareerAccount.domain == host,
            CareerAccount.status == "needs_verification",
        )
    )
    if account is not None:
        account.status = "active"
