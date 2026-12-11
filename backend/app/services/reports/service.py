"""Report settings, scheduling, generation and delivery.

The worker's tick queues a ``daily_report`` task when a user's local report hour arrives and
an ``urgent_alert`` task for reviews, questions, or recruitment updates (at most once an hour).
Both go
through the same Postgres queue as automation, keyed so a report is built once per period.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.application import Application
from app.models.automation import TaskRun
from app.models.clarification import Clarification
from app.models.recruitment import RecruitmentMessage
from app.models.report import NotificationSettings, Report
from app.models.user import User
from app.services.automation import queue
from app.services.reports import content as build
from app.services.reports import mailer
from app.services.reports.schemas import NotificationSettingsIn

ALERT_COOLDOWN = timedelta(hours=1)


def get_settings(db: Session, user_id: uuid.UUID) -> NotificationSettings:
    prefs = db.scalar(select(NotificationSettings).where(NotificationSettings.user_id == user_id))
    if prefs is None:
        db.execute(
            insert(NotificationSettings)
            .values(id=uuid.uuid4(), user_id=user_id, last_alert_check_at=queue.now())
            .on_conflict_do_nothing(index_elements=[NotificationSettings.user_id])
        )
        db.commit()
        prefs = db.scalars(
            select(NotificationSettings).where(NotificationSettings.user_id == user_id)
        ).one()
    return prefs


def next_report_time(after: datetime, hour: int, tz_name: str) -> datetime:
    """The next moment after ``after`` when it is ``hour``:00 in the user's time zone."""
    tz = ZoneInfo(tz_name)
    local = after.astimezone(tz)
    candidate = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if candidate <= local:
        candidate = (local + timedelta(days=1)).replace(
            hour=hour, minute=0, second=0, microsecond=0
        )
    return candidate.astimezone(UTC)


def update_settings(
    db: Session, user_id: uuid.UUID, data: NotificationSettingsIn
) -> NotificationSettings:
    prefs = get_settings(db, user_id)
    old_schedule = (
        prefs.daily_report,
        prefs.report_interval_hours,
        prefs.report_hour,
        prefs.timezone,
    )
    for field, value in data.model_dump().items():
        setattr(prefs, field, value)
    schedule = (prefs.daily_report, prefs.report_interval_hours, prefs.report_hour, prefs.timezone)
    if not prefs.daily_report:
        prefs.next_report_at = None
    elif schedule != old_schedule or prefs.next_report_at is None:
        at = queue.now()
        prefs.next_report_at = (
            at + timedelta(hours=prefs.report_interval_hours)
            if prefs.report_interval_hours
            else next_report_time(at, prefs.report_hour, prefs.timezone)
        )
    db.commit()
    return prefs


def tick(db: Session, at: datetime | None = None) -> int:
    """Queue due daily reports and urgent alerts. Safe to run often and concurrently."""
    at = at or queue.now()
    queued = 0
    due = list(
        db.scalars(
            select(NotificationSettings)
            .where(
                NotificationSettings.daily_report.is_(True),
                NotificationSettings.next_report_at <= at,
            )
            .with_for_update(skip_locked=True)
        )
    )
    for prefs in due:
        period_end = prefs.next_report_at
        if prefs.report_interval_hours:
            interval = timedelta(hours=prefs.report_interval_hours)
            period_start = period_end - interval
            period_end += ((at - period_end) // interval) * interval
            key = f"report:summary:{prefs.user_id}:{period_end.isoformat()}"
            payload = {
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
            }
            prefs.next_report_at = period_end + interval
        else:
            local_day = period_end.astimezone(ZoneInfo(prefs.timezone)).date().isoformat()
            key = f"report:daily:{prefs.user_id}:{local_day}"
            payload = {"period_end": period_end.isoformat()}
            prefs.next_report_at = next_report_time(at, prefs.report_hour, prefs.timezone)
        queued += queue.enqueue(db, prefs.user_id, "daily_report", key, payload=payload)

    new_question = exists().where(
        Clarification.user_id == NotificationSettings.user_id,
        Clarification.status == "pending",
        Clarification.created_at
        > func.coalesce(NotificationSettings.last_alert_check_at, NotificationSettings.created_at),
    )
    new_mail = exists().where(
        RecruitmentMessage.user_id == NotificationSettings.user_id,
        RecruitmentMessage.category.in_(build.URGENT_MAIL),
        RecruitmentMessage.suspicious.is_(False),
        RecruitmentMessage.created_at
        > func.coalesce(NotificationSettings.last_alert_check_at, NotificationSettings.created_at),
    )
    new_review = exists().where(
        Application.user_id == NotificationSettings.user_id,
        Application.status.in_(build.REVIEW_STATUSES),
        build.application_reviews_since(
            func.coalesce(NotificationSettings.last_alert_check_at, NotificationSettings.created_at)
        )
        .correlate(NotificationSettings)
        .exists(),
    )
    waiting = list(
        db.scalars(
            select(NotificationSettings)
            .where(
                NotificationSettings.urgent_alerts.is_(True), new_question | new_mail | new_review
            )
            .with_for_update(skip_locked=True)
        )
    )
    for prefs in waiting:
        if _alerted_since(db, prefs.user_id, at - ALERT_COOLDOWN):
            continue  # at most one alert an hour; a later tick picks these questions up
        since = prefs.last_alert_check_at or prefs.created_at
        slot = int(at.timestamp() // ALERT_COOLDOWN.total_seconds())
        if queue.enqueue(
            db,
            prefs.user_id,
            "urgent_alert",
            f"report:urgent:{prefs.user_id}:{slot}",
            payload={"since": since.isoformat(), "until": at.isoformat()},
        ):
            prefs.last_alert_check_at = at
            queued += 1
    db.commit()
    return queued


def _alerted_since(db: Session, user_id: uuid.UUID, since: datetime) -> bool:
    return (
        db.scalar(
            select(func.count())
            .select_from(TaskRun)
            .where(
                TaskRun.user_id == user_id,
                TaskRun.kind == "urgent_alert",
                TaskRun.created_at >= since,
            )
        )
        or 0
    ) > 0


def _store(
    db: Session,
    user_id: uuid.UUID,
    *,
    kind: str,
    key: str,
    start: datetime,
    end: datetime,
    subject: str,
    body: str,
    data: dict[str, Any],
) -> Report:
    existing = db.scalar(select(Report).where(Report.report_key == key))
    if existing is not None:
        return existing
    report = Report(
        user_id=user_id,
        kind=kind,
        report_key=key,
        period_start=start,
        period_end=end,
        subject=build.clean(subject, 200),
        body_text=body,
        content=data,
    )
    db.add(report)
    db.commit()
    return report


def deliver(db: Session, settings: Settings, report: Report) -> None:
    """Email the report when the user asked for it and SMTP is configured; otherwise keep it
    in the in-app outbox. Raises ``MailError`` after recording a failure."""
    prefs = get_settings(db, report.user_id)
    if report.delivery == "sent" or not (prefs.email_delivery and mailer.configured(settings)):
        return
    recipient = db.scalars(select(User.email).where(User.id == report.user_id)).one()
    try:
        mailer.send(settings, recipient, report.subject, report.body_text)
    except mailer.MailError as exc:
        report.delivery, report.delivery_error = "failed", str(exc)[:300]
        db.commit()
        raise
    report.delivery, report.sent_at, report.delivery_error = "sent", queue.now(), None
    db.commit()


def generate_daily(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    period_end: datetime,
    *,
    period_start: datetime | None = None,
) -> Report:
    start = period_start or period_end - timedelta(days=1)
    kind = "daily" if period_start is None else "summary"
    data = build.build_daily(db, user_id, start, period_end)
    key = f"{kind}:{user_id}:{period_end.isoformat()}"
    return _store(
        db,
        user_id,
        kind=kind,
        key=key,
        start=start,
        end=period_end,
        subject=build.daily_subject(data, interval=period_start is not None),
        body=build.render_daily(
            data,
            settings.app_url,
            hours=int((period_end - start).total_seconds() // 3600),
        ),
        data=data,
    )


def generate_urgent(
    db: Session, settings: Settings, user_id: uuid.UUID, since: datetime, until: datetime, key: str
) -> Report | None:
    data = build.pending_clarifications(db, user_id, since=since)
    data["messages"] = build.urgent_mail(db, user_id, since)
    data["reviews"] = build.pending_reviews(db, user_id, since, until)
    if data["pending"] == 0 and not data["messages"] and not data["reviews"]:
        return None  # Nothing still needs attention.
    return _store(
        db,
        user_id,
        kind="urgent",
        key=key,
        start=since,
        end=until,
        subject=build.urgent_subject(data),
        body=build.render_urgent(data, settings.app_url),
        data=data,
    )


def preview(db: Session, settings: Settings, user_id: uuid.UUID) -> dict[str, Any]:
    end = queue.now()
    prefs = get_settings(db, user_id)
    interval = prefs.report_interval_hours if prefs.daily_report else None
    hours = interval or 24
    data = build.build_daily(db, user_id, end - timedelta(hours=hours), end)
    return {
        "subject": build.daily_subject(data, interval=interval is not None),
        "body_text": build.render_daily(data, settings.app_url, hours=hours),
        "content": data,
    }


def list_reports(db: Session, user_id: uuid.UUID, limit: int) -> list[Report]:
    return list(
        db.scalars(
            select(Report)
            .where(Report.user_id == user_id)
            .order_by(Report.created_at.desc(), Report.id)
            .limit(limit)
        )
    )


def get_report(db: Session, user_id: uuid.UUID, report_id: uuid.UUID) -> Report | None:
    report = db.scalar(select(Report).where(Report.id == report_id, Report.user_id == user_id))
    if report is not None and report.read_at is None:
        report.read_at = queue.now()
        db.commit()
    return report


def unread_count(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Report)
            .where(Report.user_id == user_id, Report.read_at.is_(None))
        )
        or 0
    )
