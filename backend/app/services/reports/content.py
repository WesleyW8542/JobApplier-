"""What goes into a report, and how it reads as plain text.

Reports are built from an explicit allow-list: counts, job titles and companies, application
statuses, AI usage totals and task outcomes. The builder never reads the credential vault,
profile answers, documents, email messages or AI output text, so none of it can leak into a
report (D29). Text that came from job boards is cleaned of control characters and trimmed.
Reports are sent as text/plain only, so there is no HTML to inject into.
"""

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.ai import AIUsageEvent
from app.models.application import Application, ApplicationEvent
from app.models.automation import AutomationSettings, TaskRun
from app.models.clarification import Clarification
from app.models.jobs import Job
from app.models.matching import JobMatch
from app.services.discovery import service as discovery

TOP_JOBS = 5
LIST_ITEMS = 5
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ‪-‮⁦-⁩]+")
REVIEW_STATUSES = ("needs_review", "preview_ready")


def clean(text: str | None, limit: int = 120) -> str:
    """One safe line: no control or bidi characters, no newlines, bounded length."""
    flat = " ".join(_CONTROL.sub(" ", text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _jobs(db: Session, user_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    prefs = discovery.get_preferences(db, user_id)
    threshold = prefs.min_score if prefs else 60
    new_jobs = (
        db.scalar(
            select(func.count())
            .select_from(Job)
            .where(
                Job.first_seen_at >= start, Job.first_seen_at < end, discovery.visible_to(user_id)
            )
        )
        or 0
    )
    recommended = (
        select(Job.id, Job.company, Job.title, JobMatch.score)
        .join(JobMatch, JobMatch.job_id == Job.id)
        .where(
            JobMatch.user_id == user_id,
            Job.first_seen_at >= start,
            Job.first_seen_at < end,
            Job.status == "open",
            JobMatch.score >= threshold,
            JobMatch.eligibility_status.in_(["eligible", "needs_review"]),
            JobMatch.state != "dismissed",
            discovery.visible_to(user_id),
        )
        .order_by(JobMatch.score.desc(), Job.id)
    )
    rows = db.execute(recommended).all()
    return {
        "new": new_jobs,
        "recommended": len(rows),
        "threshold": threshold,
        "top": [
            {
                "job_id": str(r.id),
                "company": clean(r.company),
                "title": clean(r.title),
                "score": r.score,
            }
            for r in rows[:TOP_JOBS]
        ],
    }


def _applications(
    db: Session, user_id: uuid.UUID, start: datetime, end: datetime
) -> dict[str, Any]:
    events = db.execute(
        select(ApplicationEvent.status, func.count())
        .where(
            ApplicationEvent.user_id == user_id,
            ApplicationEvent.created_at >= start,
            ApplicationEvent.created_at < end,
        )
        .group_by(ApplicationEvent.status)
    ).all()
    awaiting = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .where(Application.user_id == user_id, Application.status.in_(REVIEW_STATUSES))
        )
        or 0
    )
    submitted = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .where(Application.user_id == user_id, Application.status == "submitted")
        )
        or 0
    )
    return {
        "events": {s: n for s, n in events},
        "awaiting_review": awaiting,
        "submitted": submitted,
    }


def pending_clarifications(
    db: Session, user_id: uuid.UUID, since: datetime | None = None
) -> dict[str, Any]:
    """Pending questions by company and job title. The question text itself is left out:
    it can be sensitive, and the app shows it after sign-in."""
    query = (
        select(Job.company, Job.title)
        .select_from(Clarification)
        .join(Application, Application.id == Clarification.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(Clarification.user_id == user_id, Clarification.status == "pending")
    )
    if since is not None:
        query = query.where(Clarification.created_at > since)
    rows = db.execute(query.order_by(Clarification.created_at.desc())).all()
    return {
        "pending": len(rows),
        "items": [
            {"company": clean(r.company), "title": clean(r.title)} for r in rows[:LIST_ITEMS]
        ],
    }


def _ai(db: Session, user_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    window = (
        AIUsageEvent.user_id == user_id,
        AIUsageEvent.created_at >= start,
        AIUsageEvent.created_at < end,
    )
    total, ok, paid, tokens_in, tokens_out, cost = db.execute(
        select(
            func.count(),
            func.count().filter(AIUsageEvent.status == "ok"),
            func.count().filter(AIUsageEvent.billing_mode == "api_key"),
            func.coalesce(func.sum(AIUsageEvent.input_tokens), 0),
            func.coalesce(func.sum(AIUsageEvent.output_tokens), 0),
            func.sum(AIUsageEvent.reported_cost_usd),
        ).where(*window)
    ).one()
    by_provider = db.execute(
        select(AIUsageEvent.provider, func.count()).where(*window).group_by(AIUsageEvent.provider)
    ).all()
    return {
        "requests": total,
        "succeeded": ok,
        "paid_api_requests": paid,
        "input_tokens": int(tokens_in),
        "output_tokens": int(tokens_out),
        # Only what providers reported; None when nothing was reported (never estimated).
        "reported_cost_usd": round(float(cost), 4) if cost is not None else None,
        "by_provider": {p: n for p, n in by_provider},
    }


def _automation(db: Session, user_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    rows = db.execute(
        select(TaskRun.state, func.count())
        .where(
            TaskRun.user_id == user_id,
            TaskRun.created_at >= start,
            TaskRun.created_at < end,
            TaskRun.kind.not_in(["daily_report", "urgent_alert"]),
        )
        .group_by(TaskRun.state)
    ).all()
    prefs = db.scalar(select(AutomationSettings).where(AutomationSettings.user_id == user_id))
    return {
        "tasks": {s: n for s, n in rows},
        "enabled": bool(prefs and prefs.enabled),
        "paused": bool(prefs and prefs.paused),
    }


def build_daily(db: Session, user_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    return {
        "jobs": _jobs(db, user_id, start, end),
        "applications": _applications(db, user_id, start, end),
        "clarifications": pending_clarifications(db, user_id),
        "ai": _ai(db, user_id, start, end),
        "automation": _automation(db, user_id, start, end),
    }


def _plural(n: int, word: str) -> str:
    if n == 1:
        return f"{n} {word}"
    suffix = "es" if word.endswith(("ch", "sh", "s", "x")) else "s"
    return f"{n} {word}{suffix}"


def daily_subject(content: dict[str, Any]) -> str:
    parts = [_plural(content["jobs"]["recommended"], "new match")]
    if content["clarifications"]["pending"]:
        parts.append(_plural(content["clarifications"]["pending"], "question") + " waiting")
    if content["applications"]["awaiting_review"]:
        parts.append(_plural(content["applications"]["awaiting_review"], "draft") + " to review")
    return "JobApplier daily report: " + ", ".join(parts)


def render_daily(content: dict[str, Any], app_url: str) -> str:
    jobs, apps = content["jobs"], content["applications"]
    clar, ai, auto = content["clarifications"], content["ai"], content["automation"]
    lines = ["Your JobApplier summary for the last 24 hours.", "", "JOBS"]
    lines.append(f"- {_plural(jobs['new'], 'new job')} from the boards you follow")
    lines.append(
        f"- {_plural(jobs['recommended'], 'recommended match')} (score {jobs['threshold']}+)"
    )
    for j in jobs["top"]:
        lines.append(f"    {j['score']:>3}  {j['title']} — {j['company']}")
    lines += ["", "APPLICATIONS"]
    lines.append(f"- {_plural(apps['awaiting_review'], 'draft')} waiting for your review")
    for status, n in sorted(apps["events"].items()):
        lines.append(f"- {status.replace('_', ' ')}: {n}")
    lines.append("- Nothing is submitted without your approval.")
    lines += ["", "QUESTIONS WAITING FOR YOU"]
    lines.append(f"- {clar['pending']} pending")
    for item in clar["items"]:
        lines.append(f"    {item['title']} — {item['company']}")
    lines += ["", "AI USAGE"]
    lines.append(f"- {_plural(ai['requests'], 'request')} ({ai['succeeded']} succeeded)")
    if ai["requests"]:
        providers = ", ".join(f"{p}: {n}" for p, n in sorted(ai["by_provider"].items()))
        lines.append(f"- By provider: {providers}")
        lines.append(f"- Tokens: {ai['input_tokens']} in, {ai['output_tokens']} out")
        lines.append(f"- Paid API requests: {ai['paid_api_requests']}")
        if ai["reported_cost_usd"] is not None:
            lines.append(f"- Cost reported by providers: ${ai['reported_cost_usd']:.4f}")
    lines += ["", "AUTOMATION"]
    state = "paused" if auto["paused"] else ("on" if auto["enabled"] else "off")
    lines.append(f"- Background automation is {state}")
    if auto["tasks"]:
        lines.append("- Tasks: " + ", ".join(f"{s} {n}" for s, n in sorted(auto["tasks"].items())))
    lines += ["", f"Open JobApplier: {app_url.rstrip('/')}/", ""]
    lines.append("You get this because daily reports are on. Turn them off on the Reports page.")
    return "\n".join(lines)


def urgent_subject(content: dict[str, Any]) -> str:
    verb = "needs" if content["pending"] == 1 else "need"
    return f"JobApplier: {_plural(content['pending'], 'application question')} {verb} your answer"


def render_urgent(content: dict[str, Any], app_url: str) -> str:
    lines = ["Applications are waiting on answers only you can give.", ""]
    for item in content["items"]:
        lines.append(f"- {item['title']} — {item['company']}")
    if content["pending"] > len(content["items"]):
        lines.append(f"- and {content['pending'] - len(content['items'])} more")
    lines += ["", f"Answer them: {app_url.rstrip('/')}/clarifications", ""]
    lines.append("Turn these alerts off on the Reports page.")
    return "\n".join(lines)
