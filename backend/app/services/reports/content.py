"""What goes into a report, and how it reads as plain text.

Reports are built from an explicit allow-list: counts, job titles and companies, application
statuses, AI usage totals and task outcomes. The builder never reads the credential vault,
profile answers, documents, email messages or AI output text, so none of it can leak into a
report (D29). Text that came from job boards is cleaned of control characters and trimmed.
Reports are sent as text/plain only, so there is no HTML to inject into.
"""

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.ai import AIUsageEvent
from app.models.application import Application, ApplicationEvent
from app.models.automation import AutomationSettings, TaskRun
from app.models.clarification import Clarification
from app.models.jobs import Job
from app.models.matching import JobMatch
from app.models.recruitment import RecruitmentMessage
from app.services.discovery import service as discovery

TOP_JOBS = 5
LIST_ITEMS = 5
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ‪-‮⁦-⁩]+")
# Waiting on the user: a preview to review, or a submission only they can confirm (M20).
REVIEW_STATUSES = ("needs_review", "preview_ready", "submission_unverified")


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


def application_reviews_since(since: datetime):
    return (
        select(ApplicationEvent.application_id)
        .where(
            ApplicationEvent.user_id == Application.user_id,
            ApplicationEvent.application_id == Application.id,
            ApplicationEvent.status.in_(REVIEW_STATUSES),
            ApplicationEvent.created_at > since,
        )
        .correlate(Application)
    )


def pending_reviews(
    db: Session, user_id: uuid.UUID, since: datetime, until: datetime
) -> list[dict[str, str]]:
    rows = db.execute(
        select(Job.title, Job.company)
        .select_from(Application)
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Application.status.in_(REVIEW_STATUSES),
            application_reviews_since(since).where(ApplicationEvent.created_at <= until).exists(),
        )
        .order_by(Application.updated_at.desc(), Application.id)
    )
    return [{"title": clean(row.title), "company": clean(row.company)} for row in rows]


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
    recent_submissions = db.execute(
        select(Job.title, Job.company, Application.submission_target)
        .select_from(Application)
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == user_id,
            Application.status == "submitted",
            Application.submitted_at >= start,
            Application.submitted_at < end,
        )
        .order_by(Application.submitted_at.desc(), Application.id)
        .limit(LIST_ITEMS)
    )
    return {
        "events": {s: n for s, n in events},
        "awaiting_review": awaiting,
        "submitted": submitted,
        "recent_submissions": [
            {
                "title": clean(row.title),
                "company": clean(row.company),
                "practice": row.submission_target == "practice",
            }
            for row in recent_submissions
        ],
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


URGENT_MAIL = ("interview", "assessment", "offer", "action_required")


def _earliest(deadlines: list[dict[str, str]]) -> str | None:
    return min((d["date"] for d in deadlines), default=None)


def _recruitment(db: Session, user_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    """Recruitment mail by category, plus deadlines in the next week. Only category, company
    and dates: subjects, snippets and deadline sentences are email text and stay in the app."""
    window = (
        RecruitmentMessage.user_id == user_id,
        RecruitmentMessage.received_at >= start,
        RecruitmentMessage.received_at < end,
    )
    rows = db.execute(
        select(RecruitmentMessage.category, func.count())
        .where(*window, RecruitmentMessage.suspicious.is_(False))
        .group_by(RecruitmentMessage.category)
    ).all()
    suspicious = (
        db.scalar(
            select(func.count())
            .select_from(RecruitmentMessage)
            .where(*window, RecruitmentMessage.suspicious.is_(True))
        )
        or 0
    )
    today = end.date()
    soon = []
    for company, category, deadlines in db.execute(
        select(
            RecruitmentMessage.company, RecruitmentMessage.category, RecruitmentMessage.deadlines
        ).where(
            RecruitmentMessage.user_id == user_id,
            RecruitmentMessage.suspicious.is_(False),
            RecruitmentMessage.deadlines != [],
        )
    ).all():
        for d in deadlines:
            if today.isoformat() <= d["date"] <= (today + timedelta(days=7)).isoformat():
                soon.append(
                    {
                        "date": d["date"],
                        "company": clean(company) or "Unknown company",
                        "category": category,
                    }
                )
    soon.sort(key=lambda i: (i["date"], i["company"]))
    return {
        "by_category": {c: n for c, n in rows},
        "suspicious": suspicious,
        "deadlines": soon[:LIST_ITEMS],
    }


def urgent_mail(db: Session, user_id: uuid.UUID, since: datetime) -> list[dict[str, Any]]:
    rows = db.execute(
        select(
            RecruitmentMessage.company, RecruitmentMessage.category, RecruitmentMessage.deadlines
        )
        .where(
            RecruitmentMessage.user_id == user_id,
            RecruitmentMessage.created_at > since,
            RecruitmentMessage.category.in_(URGENT_MAIL),
            RecruitmentMessage.suspicious.is_(False),
        )
        .order_by(RecruitmentMessage.received_at.desc())
    ).all()
    return [
        {
            "company": clean(r.company) or "Unknown company",
            "category": r.category,
            "deadline": _earliest(r.deadlines),
        }
        for r in rows
    ]


def build_daily(db: Session, user_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    return {
        "jobs": _jobs(db, user_id, start, end),
        "applications": _applications(db, user_id, start, end),
        "clarifications": pending_clarifications(db, user_id),
        "recruitment": _recruitment(db, user_id, start, end),
        "ai": _ai(db, user_id, start, end),
        "automation": _automation(db, user_id, start, end),
    }


MAIL_LABEL = {
    "application_received": "application confirmed",
    "assessment": "assessment",
    "interview": "interview",
    "offer": "offer",
    "rejection": "not moving forward",
    "action_required": "action required",
}


def _plural(n: int, word: str) -> str:
    if n == 1:
        return f"{n} {word}"
    suffix = "es" if word.endswith(("ch", "sh", "s", "x")) else "s"
    return f"{n} {word}{suffix}"


def daily_subject(content: dict[str, Any], *, interval: bool = False) -> str:
    parts = [_plural(content["jobs"]["recommended"], "new match")]
    if content["clarifications"]["pending"]:
        parts.append(_plural(content["clarifications"]["pending"], "question") + " waiting")
    if content["applications"]["awaiting_review"]:
        parts.append(_plural(content["applications"]["awaiting_review"], "draft") + " to review")
    if interval:
        submissions = content["applications"]["events"].get("submitted", 0)
        parts.insert(0, _plural(submissions, "submission"))
        return "JobApplier application summary: " + ", ".join(parts)
    return "JobApplier daily report: " + ", ".join(parts)


def render_daily(content: dict[str, Any], app_url: str, *, hours: int = 24) -> str:
    jobs, apps = content["jobs"], content["applications"]
    clar, ai, auto = content["clarifications"], content["ai"], content["automation"]
    lines = [f"Your JobApplier summary covers {hours} hours.", "", "JOBS"]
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
    for item in apps.get("recent_submissions", []):
        label = "Practice submission" if item["practice"] else "Submitted"
        lines.append(f"- {label} — {item['title']} at {item['company']}")
    if apps["awaiting_review"]:
        lines.append(f"Review drafts: {app_url.rstrip('/')}/applications")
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
    rec = content.get("recruitment")
    if rec is not None:
        lines += ["", "RECRUITMENT EMAIL"]
        if rec["by_category"]:
            for category, n in sorted(rec["by_category"].items()):
                lines.append(f"- {MAIL_LABEL.get(category, category)}: {n}")
        else:
            lines.append("- No new recruitment mail")
        for d in rec["deadlines"]:
            lines.append(
                f"    due {d['date']}  {MAIL_LABEL.get(d['category'], d['category'])}"
                f" — {d['company']}"
            )
        if rec["suspicious"]:
            lines.append(f"- {_plural(rec['suspicious'], 'message')} flagged as a possible scam")
    lines += ["", "AUTOMATION"]
    state = "paused" if auto["paused"] else ("on" if auto["enabled"] else "off")
    lines.append(f"- Background automation is {state}")
    if auto["tasks"]:
        lines.append("- Tasks: " + ", ".join(f"{s} {n}" for s, n in sorted(auto["tasks"].items())))
    lines += ["", f"Open JobApplier: {app_url.rstrip('/')}/", ""]
    lines.append(
        "You get this because scheduled reports are on. Change the schedule on the Reports page."
    )
    return "\n".join(lines)


def urgent_subject(content: dict[str, Any]) -> str:
    mail = content.get("messages") or []
    if content["pending"]:
        verb = "needs" if content["pending"] == 1 else "need"
        subject = f"{_plural(content['pending'], 'application question')} {verb} your answer"
        if mail:
            subject += f", {_plural(len(mail), 'recruitment update')}"
    elif reviews := content.get("reviews"):
        subject = f"{_plural(len(reviews), 'application')} ready for review"
    else:
        verb = "needs" if len(mail) == 1 else "need"
        subject = f"{_plural(len(mail), 'recruitment update')} {verb} attention"
    return f"JobApplier: {subject}"


def render_urgent(content: dict[str, Any], app_url: str) -> str:
    base = app_url.rstrip("/")
    lines: list[str] = []
    if content["pending"]:
        lines += ["Applications are waiting on answers only you can give.", ""]
        for item in content["items"]:
            lines.append(f"- {item['title']} — {item['company']}")
        if content["pending"] > len(content["items"]):
            lines.append(f"- and {content['pending'] - len(content['items'])} more")
        lines += ["", f"Answer them: {base}/clarifications", ""]
    reviews = content.get("reviews") or []
    if reviews:
        lines += ["Applications ready for your review", ""]
        for review in reviews[:LIST_ITEMS]:
            lines.append(f"- {review['title']} at {review['company']}")
        if len(reviews) > LIST_ITEMS:
            lines.append(f"- and {len(reviews) - LIST_ITEMS} more")
        lines += ["", f"Review applications: {base}/applications", ""]
    mail = content.get("messages") or []
    if mail:
        lines += ["New recruitment mail that needs attention:", ""]
        for m in mail[:LIST_ITEMS]:
            due = f" (due {m['deadline']})" if m["deadline"] else ""
            lines.append(f"- {MAIL_LABEL.get(m['category'], m['category'])}: {m['company']}{due}")
        if len(mail) > LIST_ITEMS:
            lines.append(f"- and {len(mail) - LIST_ITEMS} more")
        lines += ["", f"Open the Recruitment Inbox: {base}/inbox", ""]
    lines.append("Turn these alerts off on the Reports page.")
    return "\n".join(lines)
