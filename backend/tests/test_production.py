"""Milestone 17: operating modes and submission (to local copies of employer forms), plus
platform-wide security checks."""

import re
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.core.config import OperatingMode
from app.models.application import Application, ApplicationEvent
from app.services.applications import service as applications
from app.services.applications.ats import engine
from app.services.automation import service as automation
from app.services.reports import content as report_content
from app.worker import run_pending
from tests.conftest import register
from tests.doc_factory import SAMPLE_RESUME_LINES, make_pdf
from tests.test_ai_api import _expire_reauth
from tests.test_automation import ctx_for
from tests.test_jobs_api import H
from tests.test_matches_api import handler as boards_handler
from tests.test_matches_api import setup_user
from tests.test_profile import FULL_PROFILE

# The local Greenhouse copy asks for a country, which a US location answers.
PROFILE = {**FULL_PROFILE, "location": "Springfield, IL"}
AGE = "Are you at least 18 years old?"


def upload_resume(client) -> None:
    res = client.post(
        "/api/documents",
        data={"kind": "resume"},
        files={"file": ("practice-resume.pdf", make_pdf(SAMPLE_RESUME_LINES), "application/pdf")},
        headers=H,
    )
    assert res.status_code == 201, res.text


def ready_profile(client, app, *, remember_age: bool = False) -> dict[str, str]:
    """A user with a full profile and a résumé, following the example board. Returns the
    job ids by title. ``remember_age`` saves a reusable answer to the copy's age question."""
    app.state.discovery_transport = httpx.MockTransport(boards_handler)
    ids = setup_user(client, profile=PROFILE)
    upload_resume(client)
    if remember_age:
        res = client.post(
            "/api/answers", json={"question": AGE, "answer": "Yes", "category": "other"}, headers=H
        )
        assert res.status_code == 201, res.text
    return ids


@pytest.fixture
def ready(client, app):
    """A user with a full profile, a résumé and a draft whose preview is ready."""
    ids = ready_profile(client, app, remember_age=True)
    draft = client.post(
        f"/api/applications/by-job/{ids['Software Engineer Intern']}", headers=H
    ).json()
    preview = client.post(
        f"/api/applications/{draft['id']}/dry-run",
        headers=H,
        json={"request_id": str(uuid.uuid4())},
    ).json()
    assert preview["status"] == "preview_ready", preview
    return {"ids": ids, "application": preview}


def set_mode(client, mode, **extra):
    return client.put("/api/automation/mode", json={"mode": mode, **extra}, headers=H)


# --- operating modes -----------------------------------------------------------------


def test_mode_changes_need_a_recent_password_and_respect_the_server_ceiling(client, app):
    register(client, "ada@example.com")
    status = client.get("/api/automation/status").json()
    assert status["operating_mode"] == "dry_run" and status["max_operating_mode"] == "review"

    assert set_mode(client, "review").json()["operating_mode"] == "review"
    refused = set_mode(client, "autonomous", acknowledge_autonomous=True)
    assert refused.status_code == 409 and "up to review" in refused.json()["detail"]

    app.state.settings.max_operating_mode = OperatingMode.AUTONOMOUS
    assert set_mode(client, "autonomous").status_code == 409  # not acknowledged
    on = set_mode(client, "autonomous", acknowledge_autonomous=True).json()
    assert on["operating_mode"] == "autonomous" and on["mode_changed_at"]

    # Lowering the server ceiling caps every user immediately.
    app.state.settings.max_operating_mode = OperatingMode.DRY_RUN
    assert client.get("/api/automation/status").json()["operating_mode"] == "dry_run"

    _expire_reauth(app)
    stale = set_mode(client, "dry_run")
    assert stale.status_code == 403 and stale.json()["detail"]["code"] == "reauth_required"
    assert client.post("/api/automation/pause", headers=H).status_code == 200  # never gated


def test_review_alert_shows_only_the_users_clean_ready_preview(client, app, ready):
    application_id = ready["application"]["id"]
    assert client.get("/api/automation/status").json()["review_application_id"] is None
    assert set_mode(client, "review").status_code == 200
    assert client.get("/api/automation/status").json()["review_application_id"] == application_id

    from tests.conftest import make_client

    with make_client(app) as other:
        register(other, "other-review@example.org")
        assert set_mode(other, "review").status_code == 200
        assert other.get("/api/automation/status").json()["review_application_id"] is None

    with app.state.sessionmaker() as db:
        application = db.get(Application, uuid.UUID(application_id))
        application.missing_fields = ["Portfolio URL"]
        db.commit()

    assert client.get("/api/automation/status").json()["review_application_id"] is None


def test_review_mode_submits_to_the_practice_copy_exactly_once(client, app, ready):
    path = f"/api/applications/{ready['application']['id']}/submit"
    body = {"request_id": str(uuid.uuid4()), "confirm": True}

    blocked = client.post(path, json=body, headers=H)
    assert blocked.status_code == 409 and "Dry run" in blocked.json()["detail"]
    assert client.post(path, json={"request_id": body["request_id"]}, headers=H).status_code == 422

    set_mode(client, "review")
    client.put("/api/automation/settings", json={"submissions_daily_limit": 0}, headers=H)
    assert "limit" in client.post(path, json=body, headers=H).json()["detail"]
    client.put("/api/automation/settings", json={"submissions_daily_limit": 3}, headers=H)

    assert client.post("/api/automation/pause", headers=H).is_success
    paused = client.post(path, json=body, headers=H)
    assert paused.status_code == 409 and "paused" in paused.json()["detail"]
    assert client.post("/api/automation/resume", headers=H).is_success
    _expire_reauth(app)  # approving a reviewed preview needs a session, not a fresh password
    queued = client.post(path, json=body, headers=H)
    assert queued.status_code == 200, queued.text
    assert queued.json()["status"] == "submitting"
    run_pending(ctx_for(app), app.state.sessionmaker)
    result = client.get(path.removesuffix("/submit")).json()
    assert result["status"] == "submitted" and result["submission_target"] == "practice"
    assert result["submitted_by"] == "user" and result["confirmation_ref"].startswith("PRACTICE-")

    application_path = path.removesuffix("/submit")
    repeat_preview = client.post(
        f"{application_path}/dry-run", json={"request_id": str(uuid.uuid4())}, headers=H
    )
    assert repeat_preview.json() == result
    question = client.post(
        f"/api/clarifications/by-application/{result['id']}",
        json={"question": "Why this role?"},
        headers=H,
    )
    assert question.status_code == 409
    assert client.post(path, json=body, headers=H).json() == result  # replay
    again = client.post(path, json={**body, "request_id": str(uuid.uuid4())}, headers=H).json()
    assert again["confirmation_ref"] == result["confirmation_ref"]  # never a second submission
    run_pending(ctx_for(app), app.state.sessionmaker)  # nothing new to run
    assert client.get(path.removesuffix("/submit")).json() == result
    assert [e["status"] for e in result["events"]].count("submitted") == 1
    assert client.get("/api/automation/status").json()["submissions_today"] == 1


def test_live_review_checks_the_actual_preview_again_before_submit(client, app, ready, monkeypatch):
    application_id = ready["application"]["id"]
    path = f"/api/applications/{application_id}"
    original_router = engine._router

    def local_form(target, live, replica, *, submit=False, scope=None):
        assert live
        # Serve the local replica even while exercising the live submission decisions.
        return original_router(target, False, replica)

    monkeypatch.setattr(engine, "_router", local_form)
    app.state.settings.employer_submission = True
    assert set_mode(client, "review").status_code == 200

    def submit(target="employer"):
        return client.post(
            f"{path}/submit",
            headers=H,
            json={"request_id": str(uuid.uuid4()), "confirm": True, "target": target},
        )

    assert submit("practice").status_code == 409
    assert submit().status_code == 409  # Original preview was practiced.
    preview = client.post(f"{path}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())})
    assert preview.json()["live_preview_ready"]
    profile = client.get("/api/profile").json()
    profile["full_name"] = "Synthetic Updated Name"
    assert client.put("/api/profile", headers=H, json=profile).is_success
    assert submit().json()["status"] == "submitting"
    run_pending(ctx_for(app), app.state.sessionmaker)
    changed = client.get(path).json()
    assert changed["status"] == "preview_ready" and changed["submitted_at"] is None
    assert "changed" in changed["status_detail"]
    assert submit().json()["status"] == "submitting"
    run_pending(ctx_for(app), app.state.sessionmaker)
    sent = client.get(path).json()
    assert sent["status"] == "submitted" and sent["submission_target"] == "employer"


def test_changing_to_live_requires_new_autonomous_approval(client, app):
    register(client, "live-approval@example.org")
    app.state.settings.max_operating_mode = OperatingMode.AUTONOMOUS
    assert set_mode(client, "autonomous", acknowledge_autonomous=True).status_code == 200
    app.state.settings.employer_submission = True
    assert client.get("/api/automation/status").json()["operating_mode"] == "review"
    assert set_mode(client, "autonomous", acknowledge_autonomous=True).status_code == 200
    assert client.get("/api/automation/status").json()["operating_mode"] == "autonomous"


def test_unready_applications_are_not_submitted(client, app):
    app.state.discovery_transport = httpx.MockTransport(boards_handler)
    ids = setup_user(client)
    set_mode(client, "review")
    draft = client.post(
        f"/api/applications/by-job/{ids['Software Engineer Intern']}", headers=H
    ).json()
    res = client.post(
        f"/api/applications/{draft['id']}/submit",
        headers=H,
        json={"request_id": str(uuid.uuid4()), "confirm": True},
    )
    assert res.status_code == 409 and "preview" in res.json()["detail"]
    other = client.post(
        f"/api/applications/{uuid.uuid4()}/submit",
        headers=H,
        json={"request_id": str(uuid.uuid4()), "confirm": True},
    )
    assert other.status_code == 404


def test_autonomous_mode_submits_eligible_drafts_within_the_limit(client, app):
    ready_profile(client, app, remember_age=True)
    client.put(
        "/api/jobs/preferences",
        json={"min_score": 0, "interests": ["Software Engineering", "Data Engineering"]},
        headers=H,
    )
    app.state.settings.max_operating_mode = OperatingMode.AUTONOMOUS
    set_mode(client, "autonomous", acknowledge_autonomous=True)
    client.put(
        "/api/automation/settings",
        headers=H,
        json={
            "enabled": True,
            "prepare_drafts": True,
            "drafts_daily_limit": 2,
            "submissions_daily_limit": 1,
        },
    )
    with app.state.sessionmaker() as db:
        assert automation.tick(db) == 1

    ctx = ctx_for(app, max_operating_mode=OperatingMode.AUTONOMOUS)
    run_pending(ctx, app.state.sessionmaker)

    drafts = [t for t in client.get("/api/automation/tasks").json() if t["kind"] == "prepare_draft"]
    assert len(drafts) == 2 and all(t["state"] == "succeeded" for t in drafts), drafts
    assert sorted(t["result"]["submitted"] for t in drafts) == [False, True]
    with app.state.sessionmaker() as db:
        apps = list(db.scalars(select(Application)))
        submitted = [a for a in apps if a.status == "submitted"]
        assert len(submitted) == 1 and submitted[0].submitted_by == "automation"
        assert submitted[0].submission_target == "practice"
        events = db.scalars(select(ApplicationEvent.status)).all()
        data = report_content.build_daily(
            db,
            apps[0].user_id,
            submitted[0].submitted_at.replace(hour=0),
            submitted[0].submitted_at.replace(hour=23),
        )
    assert events.count("submitted") == 1
    assert data["applications"]["submitted"] == 1


def test_queued_autonomous_submission_returns_to_review_after_mode_change(client, app, ready):
    application_id = uuid.UUID(ready["application"]["id"])
    app.state.settings.max_operating_mode = OperatingMode.AUTONOMOUS
    assert set_mode(client, "autonomous", acknowledge_autonomous=True).status_code == 200
    assert (
        client.put(
            "/api/automation/settings",
            headers=H,
            json={"enabled": True, "prepare_drafts": True},
        ).status_code
        == 200
    )

    with app.state.sessionmaker() as db:
        application = db.get(Application, application_id)
        _, queued = applications.request_submit(
            db, application.user_id, application_id, uuid.uuid4(), by="automation"
        )
        assert queued

    assert set_mode(client, "review").status_code == 200
    run_pending(ctx_for(app, max_operating_mode=OperatingMode.AUTONOMOUS), app.state.sessionmaker)
    detail = client.get(f"/api/applications/{application_id}").json()
    assert detail["status"] == "preview_ready"
    assert detail["submitted_at"] is None


def test_review_mode_automation_never_submits(client, app):
    ready_profile(client, app, remember_age=True)
    client.put("/api/jobs/preferences", json={"min_score": 0}, headers=H)
    set_mode(client, "review")
    client.put(
        "/api/automation/settings",
        headers=H,
        json={"enabled": True, "prepare_drafts": True, "drafts_daily_limit": 1},
    )
    client.post("/api/automation/run-now", headers=H)
    run_pending(ctx_for(app), app.state.sessionmaker)
    with app.state.sessionmaker() as db:
        statuses = db.scalars(select(Application.status)).all()
    assert statuses == ["preview_ready"]


# --- platform security ---------------------------------------------------------------

PUBLIC = {
    ("GET", "/api/health"),
    ("GET", "/api/system/info"),
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"),
}


def test_every_other_api_route_requires_a_session(app, client):
    checked = 0
    for route, operations in app.openapi()["paths"].items():
        path = re.sub(
            r"\{(\w+)\}",
            lambda m: "gmail" if m.group(1) == "provider" else str(uuid.uuid4()),
            route,
        )
        for method in operations:
            method = method.upper()
            if (method, route) in PUBLIC:
                continue
            response = client.request(method, path, headers=H)
            assert response.status_code == 401, (method, route, response.status_code)
            checked += 1
    assert checked > 80


def test_security_headers(client):
    response = client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"


def test_login_and_registration_are_rate_limited_per_ip(client):
    for i in range(20):
        r = client.post(
            "/api/auth/login",
            headers=H,
            json={"email": f"nobody{i}@example.com", "password": "wrong-password-1"},
        )
        assert r.status_code == 401
    # Spoofed X-Forwarded-For from an untrusted peer doesn't reset the count.
    limited = client.post(
        "/api/auth/login",
        headers={**H, "X-Forwarded-For": "203.0.113.9"},
        json={"email": "x@example.com", "password": "wrong-password-1"},
    )
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
    assert "network" in limited.json()["detail"]

    for i in range(10):
        assert (
            client.post(
                "/api/auth/register",
                headers=H,
                json={"email": f"new{i}@example.com", "password": "correct-horse-battery"},
            ).status_code
            == 201
        )
    assert (
        client.post(
            "/api/auth/register",
            headers=H,
            json={"email": "new10@example.com", "password": "correct-horse-battery"},
        ).status_code
        == 429
    )


def test_forwarded_address_is_trusted_only_from_the_local_proxy():
    from starlette.requests import Request

    from app.core.ratelimit import client_ip

    def req(peer, xff):
        scope = {"type": "http", "client": (peer, 1), "headers": [(b"x-forwarded-for", xff)]}
        return Request(scope)

    assert client_ip(req("127.0.0.1", b"198.51.100.1, 203.0.113.5")) == "203.0.113.5"
    assert client_ip(req("192.0.2.7", b"203.0.113.5")) == "192.0.2.7"


def test_account_deletion_removes_everything_and_needs_the_password(client, app):
    from sqlalchemy import func, text

    from app.models import Base
    from tests.conftest import make_client

    me = register(client, "ada@example.com")
    upload_resume(client)
    client.post(
        "/api/credentials",
        headers=H,
        json={
            "domain": "careers.example.com",
            "company": "Example",
            "username": "ada.portal@example.org",
            "password": "Synthetic-Pw-77!",
        },
    )
    other = make_client(app)
    register(other, "bob@example.com")
    with app.state.sessionmaker() as db:
        key = db.scalar(text("SELECT storage_key FROM documents"))
    stored = app.state.storage._path(key)
    assert stored.exists()

    body = {"password": "correct-horse-battery", "confirm_email": "ada@example.com"}
    wrong = {**body, "password": "not-my-password"}
    assert client.request("DELETE", "/api/auth/me", json=wrong, headers=H).status_code == 401
    mismatch = {**body, "confirm_email": "bob@example.com"}
    assert client.request("DELETE", "/api/auth/me", json=mismatch, headers=H).status_code == 400

    gone = client.request("DELETE", "/api/auth/me", json=body, headers=H)
    assert gone.status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert not stored.exists()
    with app.state.sessionmaker() as db:
        for table in Base.metadata.sorted_tables:
            if "user_id" in table.c:
                left = db.scalar(
                    select(func.count())
                    .select_from(table)
                    .where(table.c.user_id == uuid.UUID(me["id"]))
                )
                assert left == 0, table.name
    assert other.get("/api/auth/me").json()["email"] == "bob@example.com"
    login = client.post(
        "/api/auth/login",
        headers=H,
        json={"email": "ada@example.com", "password": "correct-horse-battery"},
    )
    assert login.status_code == 401
