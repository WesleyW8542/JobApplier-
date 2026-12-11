"""Recruitment mail: classification, mailbox sync, linking, corrections, worker and reports."""

import base64
import dataclasses
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, update

from app.models.application import Application
from app.models.email import EmailConnection
from app.models.recruitment import RecruitmentMessage
from app.services.automation import queue
from app.services.email import connections, oauth
from app.services.recruitment import classify
from app.services.recruitment import service as recruitment
from app.services.reports import content as report_content
from app.services.reports import service as reports
from app.worker import run_pending
from tests.conftest import register
from tests.discovery_fixtures import FakeBoards
from tests.test_automation import ctx_for
from tests.test_jobs_api import H, add, fetch

NOW = datetime.now(UTC)
SOON = NOW + timedelta(days=5)
SCAM_TEXT = "Buy your own equipment with gift cards and message us on Telegram."


def b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def gmail_message(mid, sender, subject, *, plain=None, html=None, minutes_ago=60):
    parts = []
    if plain is not None:
        parts.append({"mimeType": "text/plain", "body": {"data": b64(plain)}})
    if html is not None:
        parts.append({"mimeType": "text/html", "body": {"data": b64(html)}})
    parts.append(
        {"mimeType": "application/pdf", "filename": "offer.pdf", "body": {"attachmentId": "x"}}
    )
    return {
        "id": mid,
        "internalDate": str(int((NOW - timedelta(minutes=minutes_ago)).timestamp() * 1000)),
        "payload": {
            "mimeType": "multipart/mixed",
            "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": subject}],
            "parts": parts,
        },
    }


INBOX = {
    "m1": gmail_message(
        "m1",
        "Example Labs Recruiting <no-reply@greenhouse-mail.io>",
        "Thank you for applying to Example Labs",
        plain="We have received your application for Software Engineer Intern.",
        minutes_ago=300,
    ),
    "m2": gmail_message(
        "m2",
        "Example Labs <talent@examplelabs.com>",
        "Interview invitation - Software Engineer Intern",
        html=f"<p>Please book a time by <b>{SOON:%B %d, %Y}</b>.</p><script>x()</script>",
        minutes_ago=200,
    ),
    "m3": gmail_message(
        "m3",
        "Hiring Manager <recruit.example@gmail.com>",
        "Job offer from Example Labs",
        plain=SCAM_TEXT,
        minutes_ago=100,
    ),
    "m4": gmail_message(
        "m4",
        "Example Labs <no-reply@examplelabs.com>",
        "Your verification code",
        plain="Your application verification code is 123456.",
        minutes_ago=90,
    ),
    "m5": gmail_message(
        "m5",
        "Shop <deals@shop.example>",
        "Big sale on our new role-playing game",
        plain="Huge discounts this week.",
        minutes_ago=80,
    ),
}


class FakeMail:
    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.inbox = dict(INBOX)
        self.access = "synthetic-mail-access"
        self.refresh_fails = False
        self.list_status = 200
        self.graph_items: list[dict] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host, path = request.url.host, request.url.path
        if path.endswith("/token"):
            if self.refresh_fails:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.access = "synthetic-mail-access-2"
            scope = (
                "https://www.googleapis.com/auth/gmail.readonly"
                if host == "oauth2.googleapis.com"
                else "Mail.Read User.Read"
            )
            return httpx.Response(
                200,
                json={
                    "access_token": self.access,
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "scope": scope,
                    "refresh_token": "synthetic-mail-refresh",
                },
            )
        assert request.headers["authorization"] == f"Bearer {self.access}"
        if host == "gmail.googleapis.com":
            if path == "/gmail/v1/users/me/messages":
                q = parse_qs(request.url.query.decode())["q"][0]
                assert q.startswith("after:") and "interview" in q and "-category:promotions" in q
                if self.list_status != 200:
                    return httpx.Response(self.list_status, json={"error": "nope"})
                return httpx.Response(200, json={"messages": [{"id": k} for k in self.inbox]})
            mid = path.rsplit("/", 1)[1]
            return httpx.Response(200, json=self.inbox[mid])
        if host == "graph.microsoft.com" and path == "/v1.0/me/messages":
            assert "receivedDateTime ge" in parse_qs(request.url.query.decode())["$filter"][0]
            assert request.headers["prefer"] == 'outlook.body-content-type="text"'
            return httpx.Response(200, json={"value": self.graph_items})
        raise AssertionError(f"unexpected call {request.url}")


@pytest.fixture
def mailbox(app):
    return install_mailbox(app)


def install_mailbox(app) -> FakeMail:
    fake = FakeMail()
    app.state.email_transport = httpx.MockTransport(fake.handle)
    s = app.state.settings
    s.gmail_client_id = s.outlook_client_id = "practice-client"
    s.gmail_client_secret = s.outlook_client_secret = SecretStr("synthetic-oauth-client-value")
    return fake


def connect(app, user_id, provider="gmail", *, expired=False, tracking=True) -> uuid.UUID:
    with app.state.sessionmaker() as db:
        app.state.vault.for_user(db, user_id, create=True)
        row = EmailConnection(
            id=uuid.uuid4(),
            user_id=user_id,
            provider=provider,
            mailbox="mailbox@example.com",
            subject_id="mailbox@example.com",
            tracking_enabled=tracking,
        )
        connections._store_tokens(
            db,
            app.state.vault,
            row,
            oauth.Tokens(
                access_token="synthetic-mail-access",
                refresh_token="synthetic-mail-refresh",
                expires_in=3600,
                token_type="Bearer",
            ),
        )
        if expired:
            row.expires_at = NOW - timedelta(minutes=5)
        db.add(row)
        db.commit()
        return row.id


def setup_user(client, app, email="ada@example.com") -> dict:
    app.state.discovery_transport = FakeBoards().transport()
    me = register(client, email)
    fetch(client, add(client, "greenhouse")["id"])
    jobs = {j["title"]: j for j in client.get("/api/jobs").json()["items"]}
    application = client.post(
        f"/api/applications/by-job/{jobs['Software Engineer Intern']['id']}", headers=H
    ).json()
    return {"user_id": uuid.UUID(me["id"]), "application": application, "jobs": jobs}


# --- classification ------------------------------------------------------------------


@pytest.mark.parametrize(
    "subject, body, expected",
    [
        (
            "Your application to Example Labs",
            "Thank you for applying. Unfortunately, we will not be moving forward after your "
            "interview.",
            "rejection",
        ),
        ("Update", "We regret to inform you the position has been filled.", "rejection"),
        ("Next steps", "We'd like to invite you to a technical interview next week.", "interview"),
        ("Coding challenge", "Please complete the HackerRank assessment.", "assessment"),
        ("Action required: complete your application", "", "action_required"),
        ("Congratulations!", "We are pleased to extend an offer for the role.", "offer"),
        (
            "Application received",
            "Thanks for your application to the role.",
            "application_received",
        ),
        ("We offer great benefits", "Join our talent community newsletter.", None),
        ("Your verification code", "Thank you for applying. Code: 123456", None),
    ],
)
def test_categories(subject, body, expected):
    found = classify.categorize(subject, body)
    assert (found[0] if found else None) == expected


def test_deadlines_only_near_deadline_words_and_within_six_months():
    received = datetime(2026, 12, 1, 9, tzinfo=UTC)
    text = (
        "Our office opened on March 3, 2020. Please submit the assessment by Dec 15. "
        "Respond within 3 days. Offer expires 2027-01-05. Due 7/4/2030."
    )
    dates = [d["date"] for d in classify.deadlines(text, received)]
    assert dates == ["2026-12-04", "2026-12-15", "2027-01-05"]
    assert classify.deadlines("Due 5 Jan", received)[0]["date"] == "2027-01-05"  # rolls over


def test_scam_signals():
    flags, suspicious = classify.scam_flags("gmail.com", "offer", "Offer", SCAM_TEXT)
    assert suspicious and {"payment_request", "chat_app_interview"} <= set(flags)
    assert classify.scam_flags("gmail.com", "application_received", "Thanks", "")[1] is False
    assert classify.scam_flags("example.com", "offer", "x", "Send us your SSN")[1] is True


def test_application_matching_is_conservative():
    a = classify.Candidate(1, "Example Labs, Inc.", "Software Engineer Intern")
    b = classify.Candidate(2, "Example Labs", "Data Analyst")
    c = classify.Candidate(3, "Sample Co", "Designer")
    assert (
        classify.match_application([a, c], "Example Labs Recruiting", "greenhouse.io", "Thanks", "")
        is a
    )
    assert classify.match_application([a, b], "", "x.com", "Example Labs", "") is None  # tie
    assert classify.match_application([a, b], "", "x.com", "Example Labs data analyst", "") is b
    assert classify.match_application([c], "", "mail.sampleco.com", "Hi", "") is None
    assert classify.match_application([a], "", "examplelabs.com", "Hello", "") is a


# --- sync ----------------------------------------------------------------------------


def test_gmail_sync_classifies_links_and_updates_outcomes(client, app, mailbox):
    ctx = setup_user(client, app)
    connect(app, ctx["user_id"], expired=True)  # forces a token refresh first

    result = client.post("/api/recruitment/sync", headers=H).json()
    assert result == {
        "fetched": 5,
        "stored": 3,
        "linked": 3,
        "status_updates": 2,
        "suspicious": 1,
        "errors": [],
    }
    assert any(r.url.path.endswith("/token") for r in mailbox.requests)

    messages = client.get("/api/recruitment/messages").json()
    categories = [m["category"] for m in messages]
    assert categories == ["offer", "interview", "application_received"]  # urgent first
    offer, interview, received = messages
    assert offer["suspicious"] is True and offer["status_applied"] is None
    assert "payment_request" in offer["flags"]
    assert interview["deadlines"][0]["date"] == SOON.date().isoformat()
    assert interview["web_link"] == "https://mail.google.com/mail/u/0/#all/m2"
    assert "<script>" not in interview["snippet"] and "x()" not in interview["snippet"]
    assert received["company"] == "Example Labs" and received["status_applied"] == "applied"

    apps = client.get("/api/applications").json()
    assert apps[0]["recruitment_status"] == "interview"  # newest clear message wins

    with app.state.sessionmaker() as db:
        stored = list(db.scalars(select(RecruitmentMessage.subject)))
    assert "Your verification code" not in stored and len(stored) == 3

    deadlines = client.get("/api/recruitment/deadlines").json()
    assert [d["category"] for d in deadlines] == ["interview"]

    again = client.post("/api/recruitment/sync", headers=H).json()
    assert again["stored"] == 0 and again["fetched"] == 5  # overlap window, deduplicated


def test_tracking_is_opt_in(client, app, mailbox):
    ctx = setup_user(client, app)
    connect(app, ctx["user_id"], tracking=False)
    assert client.post("/api/recruitment/sync", headers=H).json()["fetched"] == 0
    assert mailbox.requests == []
    on = client.put("/api/recruitment/tracking/gmail", json={"enabled": True}, headers=H)
    assert on.json()["tracking_enabled"] is True
    assert (
        client.put(
            "/api/recruitment/tracking/outlook", json={"enabled": True}, headers=H
        ).status_code
        == 404
    )


def test_outlook_sync_filters_and_validates_links(client, app, mailbox):
    ctx = setup_user(client, app)
    connect(app, ctx["user_id"], provider="outlook")
    mailbox.graph_items = [
        {
            "id": "o1",
            "subject": "Online assessment for Example Labs",
            "from": {"emailAddress": {"name": "Example Labs", "address": "jobs@examplelabs.com"}},
            "receivedDateTime": NOW.isoformat().replace("+00:00", "Z"),
            "body": {"contentType": "text", "content": "Complete the coding challenge."},
            "webLink": "https://evil.example/phish",
        },
        {
            "id": "o2",
            "subject": "Weekly digest",
            "from": {"emailAddress": {"name": "News", "address": "news@example.org"}},
            "receivedDateTime": NOW.isoformat(),
            "body": {"contentType": "text", "content": "Hi"},
            "webLink": "https://outlook.office365.com/owa/?ItemID=o2",
        },
    ]
    result = client.post("/api/recruitment/sync", headers=H).json()
    assert result["fetched"] == 1 and result["stored"] == 1  # the digest never leaves fetch
    msg = client.get("/api/recruitment/messages").json()[0]
    assert msg["category"] == "assessment" and msg["web_link"] is None


def test_provider_failures_are_recorded_safely(client, app, mailbox):
    ctx = setup_user(client, app)
    connect(app, ctx["user_id"])
    mailbox.list_status = 429
    result = client.post("/api/recruitment/sync", headers=H).json()
    assert result["stored"] == 0 and "slow down" in result["errors"][0]
    status = client.get("/api/recruitment/status").json()["mailboxes"][0]
    assert "slow down" in status["last_sync_error"] and status["last_synced_at"] is None

    mailbox.list_status = 200
    mailbox.refresh_fails = True
    with app.state.sessionmaker() as db:
        db.execute(update(EmailConnection).values(expires_at=NOW - timedelta(minutes=5)))
        db.commit()
    result = client.post("/api/recruitment/sync", headers=H).json()
    assert "Reconnect" in result["errors"][0]
    assert client.get("/api/recruitment/status").json()["mailboxes"][0]["status"] == "reconnect"


def test_user_corrections_and_clearing(client, app, mailbox):
    ctx = setup_user(client, app)
    connect(app, ctx["user_id"])
    client.post("/api/recruitment/sync", headers=H)
    offer = client.get("/api/recruitment/messages?category=offer").json()[0]

    other = client.post(
        f"/api/applications/by-job/{ctx['jobs']['Software Engineer Intern 2']['id']}", headers=H
    ).json()
    fixed = client.patch(
        f"/api/recruitment/messages/{offer['id']}",
        headers=H,
        json={"category": "rejection", "application_id": other["id"], "reviewed": True},
    ).json()
    assert fixed["category"] == "rejection" and fixed["reviewed"] is True
    assert fixed["status_applied"] == "rejected"
    by_id = {a["id"]: a for a in client.get("/api/applications").json()}
    assert by_id[other["id"]]["recruitment_status"] == "rejected"

    bad = client.patch(
        f"/api/recruitment/messages/{offer['id']}",
        headers=H,
        json={"application_id": str(uuid.uuid4())},
    )
    assert bad.status_code == 404
    assert (
        client.patch(
            f"/api/recruitment/messages/{offer['id']}", headers=H, json={"category": "spam"}
        ).status_code
        == 422
    )
    unreviewed = client.get("/api/recruitment/messages?unreviewed_only=true").json()
    assert offer["id"] not in [m["id"] for m in unreviewed]

    assert client.delete("/api/recruitment/messages", headers=H).json() == {"deleted": 3}
    assert client.get("/api/recruitment/messages").json() == []


# --- worker and reports --------------------------------------------------------------


def test_worker_syncs_hourly_and_reports_include_recruitment(client, app, mailbox):
    ctx = setup_user(client, app)
    connect(app, ctx["user_id"])
    client.get("/api/reports/settings")  # creates notification settings (alerts on)
    with app.state.sessionmaker() as db:
        assert recruitment.tick(db) == 1
        assert recruitment.tick(db) == 0  # same hour
    worker = dataclasses.replace(
        ctx_for(app), vault=app.state.vault, email_transport=app.state.email_transport
    )
    run_pending(worker, app.state.sessionmaker)
    with app.state.sessionmaker() as db:
        task = db.scalars(select(queue.TaskRun).where(queue.TaskRun.kind == "email_sync")).one()
        assert task.state == "succeeded" and task.result["stored"] == 3
        conn = db.scalars(select(EmailConnection)).one()
        assert recruitment.tick(db) == 0 and conn.last_synced_at is not None

        data = report_content.build_daily(
            db, ctx["user_id"], NOW - timedelta(days=1), NOW + timedelta(minutes=1)
        )
    rec = data["recruitment"]
    assert rec["by_category"] == {"application_received": 1, "interview": 1}
    assert rec["suspicious"] == 1 and rec["deadlines"][0]["category"] == "interview"
    body = report_content.render_daily(data, "http://localhost:3000")
    assert "RECRUITMENT EMAIL" in body and "possible scam" in body
    assert "book a time" not in body and "gift cards" not in body  # no email text

    # The interview mail triggers an urgent alert (the scam offer does not).
    with app.state.sessionmaker() as db:
        db.execute(
            update(reports.NotificationSettings).values(
                last_alert_check_at=NOW - timedelta(hours=2)
            )
        )
        db.commit()
        assert reports.tick(db) == 1
    run_pending(worker, app.state.sessionmaker)
    urgent = [r for r in client.get("/api/reports").json() if r["kind"] == "urgent"]
    detail = client.get(f"/api/reports/{urgent[0]['id']}").json()
    assert "interview: Example Labs" in detail["body_text"] and "/inbox" in detail["body_text"]
    assert "offer" not in detail["body_text"].lower()  # suspicious mail never alerts


def test_disconnecting_a_mailbox_removes_its_messages(client, app, mailbox):
    ctx = setup_user(client, app)
    connect(app, ctx["user_id"])
    client.post("/api/recruitment/sync", headers=H)
    with app.state.sessionmaker() as db:
        db.delete(db.scalars(select(EmailConnection)).one())
        db.commit()
        assert db.scalars(select(RecruitmentMessage)).all() == []
        assert db.scalars(select(Application)).all()  # applications stay
