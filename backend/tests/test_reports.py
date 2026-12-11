"""Daily reports and urgent alerts: scheduling, content safety, delivery and the API."""

import smtplib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select, update

from app.models.ai import AIUsageEvent
from app.models.application import Application, ApplicationEvent
from app.models.automation import TaskRun
from app.models.report import NotificationSettings
from app.services.automation import queue
from app.services.reports import content, mailer
from app.services.reports import service as reports
from app.worker import run_pending
from tests.conftest import register
from tests.discovery_fixtures import FakeBoards
from tests.test_automation import ctx_for
from tests.test_jobs_api import H, add, fetch

PASSWORD = "Synthetic-Vault-Pw-93!"
PORTAL_USER = "ada.portal@example.org"
QUESTION = "Describe the secret project codename you worked on."
SMTP = {
    "smtp_host": "smtp.example.test",
    "smtp_from": "reports@example.test",
    "smtp_username": "mailer",
    "smtp_password": SecretStr("smtp-app-password-xyz"),
}
SMTP_PASSWORD = "smtp-app-password-xyz"


class FakeSMTP:
    sent: list = []
    calls: list = []
    fail = False

    def __init__(self, host, port, timeout):
        FakeSMTP.calls.append(("connect", host, port))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context):
        FakeSMTP.calls.append(("starttls",))

    def login(self, user, password):
        FakeSMTP.calls.append(("login", user))

    def send_message(self, message):
        if FakeSMTP.fail:
            raise smtplib.SMTPRecipientsRefused({"x": (550, b"smtp-app-password-xyz rejected")})
        FakeSMTP.sent.append(message)


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.sent, FakeSMTP.calls, FakeSMTP.fail = [], [], False
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def setup_activity(client, app) -> dict:
    """A user with followed jobs, a draft, a pending question, a saved login and AI usage."""
    app.state.discovery_transport = FakeBoards().transport()
    me = register(client, "ada@example.com")
    client.put("/api/jobs/preferences", json={"min_score": 0}, headers=H)
    fetch(client, add(client, "greenhouse")["id"])
    client.post("/api/matches/refresh", headers=H)
    job = client.get("/api/jobs").json()["items"][0]
    application = client.post(f"/api/applications/by-job/{job['id']}", headers=H).json()
    res = client.post(
        f"/api/clarifications/by-application/{application['id']}",
        json={"question": QUESTION},
        headers=H,
    )
    assert res.status_code == 200, res.text
    res = client.post(
        "/api/credentials",
        json={
            "domain": "careers.example.com",
            "company": "Example",
            "username": PORTAL_USER,
            "password": PASSWORD,
        },
        headers=H,
    )
    assert res.status_code == 201, res.text
    with app.state.sessionmaker() as db:
        db.add(
            AIUsageEvent(
                user_id=uuid.UUID(me["id"]),
                provider="local",
                model="m",
                task="evaluate_job_match",
                billing_mode="local",
                status="ok",
                input_tokens=120,
                output_tokens=30,
            )
        )
        db.commit()
    return {"user_id": uuid.UUID(me["id"]), "job": job, "application": application}


def make_due(app, user_id) -> None:
    with app.state.sessionmaker() as db:
        db.execute(
            update(NotificationSettings)
            .where(NotificationSettings.user_id == user_id)
            .values(next_report_at=queue.now())
        )
        db.commit()


def report_tasks(app, user_id, kind):
    with app.state.sessionmaker() as db:
        return list(
            db.scalars(select(TaskRun).where(TaskRun.user_id == user_id, TaskRun.kind == kind))
        )


# --- scheduling ----------------------------------------------------------------------


def test_next_report_time_follows_the_local_clock_across_dst():
    # 2026-03-08 is the US spring-forward day: 8:00 local is 12:00 UTC, not 13:00.
    after = datetime(2026, 3, 8, 6, 0, tzinfo=UTC)
    assert reports.next_report_time(after, 8, "America/New_York") == datetime(
        2026, 3, 8, 12, 0, tzinfo=UTC
    )
    later = datetime(2026, 3, 8, 12, 0, tzinfo=UTC)  # exactly 8:00: the next one is tomorrow
    assert reports.next_report_time(later, 8, "America/New_York") == datetime(
        2026, 3, 9, 12, 0, tzinfo=UTC
    )


def test_settings_validate_and_schedule(client):
    register(client, "ada@example.com")
    body = client.get("/api/reports/settings").json()
    assert body["settings"]["daily_report"] is False and body["settings"]["urgent_alerts"] is True
    assert body["email_configured"] is False and body["recipient"] == "ada@example.com"

    for bad in ({"timezone": "Mars/Olympus"}, {"report_hour": 24}, {"recipient": "x@y.z"}):
        assert client.put("/api/reports/settings", json=bad, headers=H).status_code == 422

    on = client.put(
        "/api/reports/settings",
        headers=H,
        json={"daily_report": True, "report_hour": 7, "timezone": "Asia/Tokyo"},
    ).json()
    when = datetime.fromisoformat(on["next_report_at"])
    assert when > datetime.now(UTC) and when.astimezone(reports.ZoneInfo("Asia/Tokyo")).hour == 7
    off = client.put("/api/reports/settings", json={"daily_report": False}, headers=H).json()
    assert off["next_report_at"] is None


def test_daily_report_is_queued_once_and_holds_no_secrets(client, app):
    ctx = setup_activity(client, app)
    client.put("/api/reports/settings", json={"daily_report": True}, headers=H)
    make_due(app, ctx["user_id"])
    with app.state.sessionmaker() as db:
        assert reports.tick(db) >= 1
        assert reports.tick(db) == 0  # next one is tomorrow
    run_pending(ctx_for(app), app.state.sessionmaker)

    listed = client.get("/api/reports").json()
    daily = [r for r in listed if r["kind"] == "daily"]
    assert len(daily) == 1 and daily[0]["delivery"] == "outbox" and daily[0]["read_at"] is None
    assert client.get("/api/reports/settings").json()["unread"] >= 1
    detail = client.get(f"/api/reports/{daily[0]['id']}").json()
    reread = {r["id"]: r for r in client.get("/api/reports").json()}
    assert reread[daily[0]["id"]]["read_at"] is not None  # opening it marks it read

    body = detail["body_text"]
    assert "2 new jobs" in body and "Example Labs" in body
    assert "1 pending" in body and ctx["job"]["title"] in body
    assert "local: 1" in body and "Tokens: 120 in, 30 out" in body
    assert detail["content"]["applications"]["events"] == {"draft": 1, "awaiting_answers": 1}
    assert "question" in detail["subject"]

    everything = repr(detail)
    for secret in (PASSWORD, PORTAL_USER, QUESTION, "ada@example.com"):
        assert secret not in everything


def test_preview_builds_without_storing(client, app):
    setup_activity(client, app)
    preview = client.post("/api/reports/preview", headers=H).json()
    assert preview["subject"].startswith("JobApplier daily report")
    assert PASSWORD not in preview["body_text"]
    assert client.get("/api/reports").json() == []


def test_email_delivery_over_smtp(client, app, fake_smtp, caplog):
    ctx = setup_activity(client, app)
    client.put(
        "/api/reports/settings", json={"daily_report": True, "email_delivery": True}, headers=H
    )
    make_due(app, ctx["user_id"])
    with app.state.sessionmaker() as db:
        reports.tick(db)
    run_pending(ctx_for(app, **SMTP), app.state.sessionmaker)

    assert len(fake_smtp.sent) == 1
    message = fake_smtp.sent[0]
    assert message["To"] == "ada@example.com" and message["From"] == SMTP["smtp_from"]
    assert message.get_content_type() == "text/plain"
    assert PASSWORD not in message.get_content()
    assert ("starttls",) in fake_smtp.calls and ("login", "mailer") in fake_smtp.calls
    daily = [r for r in client.get("/api/reports").json() if r["kind"] == "daily"]
    assert daily[0]["delivery"] == "sent" and daily[0]["sent_at"]
    assert SMTP_PASSWORD not in caplog.text


def test_failed_delivery_is_recorded_and_retried(client, app, fake_smtp, caplog):
    ctx = setup_activity(client, app)
    client.put(
        "/api/reports/settings", json={"daily_report": True, "email_delivery": True}, headers=H
    )
    make_due(app, ctx["user_id"])
    with app.state.sessionmaker() as db:
        reports.tick(db)
    fake_smtp.fail = True
    run_pending(ctx_for(app, **SMTP), app.state.sessionmaker)

    daily = [r for r in client.get("/api/reports").json() if r["kind"] == "daily"]
    assert daily[0]["delivery"] == "failed"
    assert "SMTPRecipientsRefused" in daily[0]["delivery_error"]
    assert SMTP_PASSWORD not in daily[0]["delivery_error"]
    task = report_tasks(app, ctx["user_id"], "daily_report")[0]
    assert task.state == "queued" and task.attempts == 1  # backing off, will retry
    assert SMTP_PASSWORD not in caplog.text

    fake_smtp.fail = False
    with app.state.sessionmaker() as db:
        db.execute(update(TaskRun).where(TaskRun.id == task.id).values(scheduled_for=queue.now()))
        db.commit()
    run_pending(ctx_for(app, **SMTP), app.state.sessionmaker)
    reports_now = [r for r in client.get("/api/reports").json() if r["kind"] == "daily"]
    assert len(reports_now) == 1 and reports_now[0]["delivery"] == "sent"


def test_mail_refuses_plaintext_to_remote_servers():
    from app.core.config import Settings

    plain = Settings(
        _env_file=None,
        smtp_host="smtp.example.test",
        smtp_from="a@example.test",
        smtp_starttls=False,
    )
    with pytest.raises(mailer.MailError, match="TLS"):
        mailer.send(plain, "ada@example.com", "s", "b")
    unset = Settings(_env_file=None)
    assert mailer.configured(unset) is False


def test_interval_summary_uses_covered_period_and_catches_up_once(client, app):
    ctx = setup_activity(client, app)
    response = client.put(
        "/api/reports/settings",
        json={"daily_report": True, "report_interval_hours": 4, "urgent_alerts": False},
        headers=H,
    )
    assert response.status_code == 200, response.text
    due = datetime.fromisoformat(response.json()["next_report_at"])
    period_start = due - timedelta(hours=4)
    with app.state.sessionmaker() as db:
        application = db.get(Application, uuid.UUID(ctx["application"]["id"]))
        application.status = "submitted"
        application.submission_target = "practice"
        application.submitted_at = period_start + timedelta(minutes=10)
        db.add(
            ApplicationEvent(
                user_id=ctx["user_id"],
                application_id=application.id,
                status="submitted",
                created_at=application.submitted_at,
            )
        )
        db.commit()
        assert reports.tick(db, due - timedelta(seconds=1)) == 0
        late = due + timedelta(hours=4, minutes=5)
        assert reports.tick(db, late) == 1
        assert reports.tick(db, late) == 0

    assert run_pending(ctx_for(app), app.state.sessionmaker) == 1
    report = client.get("/api/reports").json()[0]
    assert report["kind"] == "summary"
    assert datetime.fromisoformat(report["period_start"]) == period_start
    assert datetime.fromisoformat(report["period_end"]) == due + timedelta(hours=4)
    assert "1 submission" in report["subject"]
    body = client.get(f"/api/reports/{report['id']}").json()["body_text"]
    assert "8 hours" in body and ctx["job"]["title"] in body
    assert (
        client.post("/api/reports/preview", headers=H)
        .json()["body_text"]
        .startswith("Your JobApplier summary covers 4 hours.")
    )


def test_review_alert_and_submission_report_use_the_application_state(client, app):
    ctx = setup_activity(client, app)
    user_id = ctx["user_id"]
    application_id = uuid.UUID(ctx["application"]["id"])
    client.get("/api/reports/settings")
    with app.state.sessionmaker() as db:
        application = db.get(Application, application_id)
        application.status = "preview_ready"
        db.add(
            ApplicationEvent(user_id=user_id, application_id=application_id, status="preview_ready")
        )
        db.commit()
        assert reports.tick(db) == 1

    assert run_pending(ctx_for(app), app.state.sessionmaker) == 1
    alert = next(r for r in client.get("/api/reports").json() if r["kind"] == "urgent")
    detail = client.get(f"/api/reports/{alert['id']}").json()
    assert "1 application ready for review" in detail["subject"]
    assert ctx["job"]["title"] in detail["body_text"]
    assert "/applications" in detail["body_text"]
    assert QUESTION not in detail["body_text"]

    with app.state.sessionmaker() as db:
        application = db.get(Application, application_id)
        application.status = "submitted"
        application.submitted_at = queue.now()
        application.submission_target = "practice"
        db.commit()

    preview = client.post("/api/reports/preview", headers=H).json()
    assert f"Practice submission — {ctx['job']['title']}" in preview["body_text"]


def test_urgent_alerts_are_rate_limited_and_leave_out_the_question(client, app):
    ctx = setup_activity(client, app)  # settings row created by the reports page or tick
    client.get("/api/reports/settings")
    uid = ctx["user_id"]
    with app.state.sessionmaker() as db:
        db.execute(
            update(NotificationSettings)
            .where(NotificationSettings.user_id == uid)
            .values(last_alert_check_at=queue.now() - timedelta(hours=2))
        )
        db.commit()
        assert reports.tick(db) == 1
        assert reports.tick(db) == 0  # nothing new since

    client.post(
        f"/api/clarifications/by-application/{ctx['application']['id']}",
        json={"question": "Another question?"},
        headers=H,
    )
    with app.state.sessionmaker() as db:
        assert reports.tick(db) == 0  # an alert already went out this hour
        assert reports.tick(db, queue.now() + timedelta(minutes=61)) == 1

    run_pending(ctx_for(app), app.state.sessionmaker)
    urgent = [r for r in client.get("/api/reports").json() if r["kind"] == "urgent"]
    assert len(urgent) >= 1
    detail = client.get(f"/api/reports/{urgent[-1]['id']}").json()
    assert ctx["job"]["title"] in detail["body_text"] and "/clarifications" in detail["body_text"]
    assert QUESTION not in repr(detail)


def test_alerts_can_be_turned_off(client, app):
    ctx = setup_activity(client, app)
    client.put("/api/reports/settings", json={"urgent_alerts": False}, headers=H)
    with app.state.sessionmaker() as db:
        db.execute(
            update(NotificationSettings).values(
                last_alert_check_at=queue.now() - timedelta(hours=2)
            )
        )
        db.commit()
        assert reports.tick(db) == 0
    assert report_tasks(app, ctx["user_id"], "urgent_alert") == []


def test_automation_pause_or_off_does_not_hold_reports(client, app):
    ctx = setup_activity(client, app)
    client.put("/api/automation/settings", json={"enabled": True}, headers=H)
    client.post("/api/automation/pause", headers=H)
    client.put("/api/reports/settings", json={"daily_report": True}, headers=H)
    make_due(app, ctx["user_id"])
    with app.state.sessionmaker() as db:
        reports.tick(db)
    client.put("/api/automation/settings", json={"enabled": False}, headers=H)
    run_pending(ctx_for(app), app.state.sessionmaker)
    assert [t.state for t in report_tasks(app, ctx["user_id"], "daily_report")] == ["succeeded"]


def test_report_wording():
    assert content._plural(1, "new match") == "1 new match"
    assert content._plural(0, "new match") == "0 new matches"
    assert content._plural(2, "draft") == "2 drafts"
    assert content.urgent_subject({"pending": 1}).endswith("question needs your answer")
    assert content.urgent_subject({"pending": 3}).endswith("questions need your answer")


def test_job_board_text_is_flattened_in_reports():
    hostile = "Engineer\r\nBcc: victim@example.com‮\x00" + "x" * 300
    flat = content.clean(hostile)
    assert "\n" not in flat and "\r" not in flat and "‮" not in flat and "\x00" not in flat
    assert len(flat) == 120 and flat.endswith("…")
