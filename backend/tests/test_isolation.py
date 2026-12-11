"""Cross-user isolation. Every private resource added later gets a test here."""

from sqlalchemy import func, select

from app.models.profile import Education
from tests.conftest import make_client, register
from tests.test_profile import FULL_PROFILE


def test_users_only_see_their_own_profile(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")

    alice.put("/api/profile", json={**FULL_PROFILE, "full_name": "Alice"})
    bob.put("/api/profile", json={**FULL_PROFILE, "full_name": "Bob", "education": []})

    assert alice.get("/api/profile").json()["full_name"] == "Alice"
    bob_view = bob.get("/api/profile").json()
    assert bob_view["full_name"] == "Bob"
    assert bob_view["education"] == []


def test_updating_one_profile_never_touches_another(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    alice.put("/api/profile", json=FULL_PROFILE)

    # Bob replaces his (empty) lists. Alice's rows must survive.
    bob.put("/api/profile", json={"education": [], "experiences": [], "projects": []})

    assert len(alice.get("/api/profile").json()["education"]) == 1
    with app.state.sessionmaker() as db:
        assert db.scalar(select(func.count()).select_from(Education)) == 1


def test_client_supplied_ids_are_ignored(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    bob_user = register(bob, "bob@example.com")
    alice.put("/api/profile", json=FULL_PROFILE)

    # Bob tries to smuggle in an owner/user id and row id. Unknown fields are dropped.
    payload = {"education": [{"school": "Hijack U", "user_id": "00000000-0000-0000-0000-000000000000",
                              "id": "00000000-0000-0000-0000-000000000001"}]}
    bob.put("/api/profile", json=payload)

    assert alice.get("/api/profile").json()["education"][0]["school"] == "Example State University"
    assert bob.get("/api/profile").json()["education"][0]["school"] == "Hijack U"
    assert bob_user["id"] != alice.get("/api/auth/me").json()["id"]


def test_session_cookie_belongs_to_one_user(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    assert alice.get("/api/auth/me").json()["email"] == "alice@example.com"
    assert bob.get("/api/auth/me").json()["email"] == "bob@example.com"


def test_documents_are_private(app):
    from tests.doc_factory import SAMPLE_RESUME_LINES, make_pdf

    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    pdf = make_pdf(SAMPLE_RESUME_LINES)
    doc = alice.post("/api/documents", data={"kind": "resume"},
                     files={"file": ("r.pdf", pdf, "application/pdf")}).json()
    doc_id = doc["id"]

    assert bob.get("/api/documents").json() == []
    # Every per-document route answers 404 for someone else's document.
    assert bob.get(f"/api/documents/{doc_id}").status_code == 404
    assert bob.get(f"/api/documents/{doc_id}/file").status_code == 404
    assert bob.patch(f"/api/documents/{doc_id}", json={"label": "mine"}).status_code == 404
    assert bob.put(f"/api/documents/{doc_id}/file",
                   files={"file": ("x.pdf", make_pdf(["x"]), "application/pdf")}).status_code == 404
    assert bob.post(f"/api/documents/{doc_id}/apply", json={}).status_code == 404
    assert bob.post(f"/api/documents/{doc_id}/dismiss").status_code == 404
    assert bob.delete(f"/api/documents/{doc_id}").status_code == 404

    # Alice's document is untouched.
    assert alice.get(f"/api/documents/{doc_id}").json()["label"] is None
    assert alice.get(f"/api/documents/{doc_id}/file").content == pdf


def test_same_file_can_be_uploaded_by_two_users(app):
    from tests.doc_factory import SAMPLE_RESUME_LINES, make_pdf

    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    pdf = make_pdf(SAMPLE_RESUME_LINES)
    for c in (alice, bob):  # duplicate detection is per user, not global
        res = c.post("/api/documents", data={"kind": "resume"}, files={"file": ("r.pdf", pdf, "application/pdf")})
        assert res.status_code == 201


def test_knowledge_files_and_search_are_private(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    f = alice.post("/api/knowledge/files",
                   json={"path": "Secret", "content": "# Plans\nquantum widget roadmap"}).json()
    fid = f["id"]

    assert bob.get("/api/knowledge/files").json() == []
    assert bob.get(f"/api/knowledge/files/{fid}").status_code == 404
    assert bob.patch(f"/api/knowledge/files/{fid}", json={"content": "x"}).status_code == 404
    assert bob.delete(f"/api/knowledge/files/{fid}").status_code == 404
    assert bob.get("/api/knowledge/search", params={"q": "quantum widget"}).json() == []
    # Bob can use the same path; paths are unique per user only.
    assert bob.post("/api/knowledge/files", json={"path": "Secret"}).status_code == 201

    assert alice.get("/api/knowledge/search", params={"q": "quantum widget"}).json()
    assert "quantum" in alice.get(f"/api/knowledge/files/{fid}").json()["content"]


def test_answers_are_private(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    a = alice.post("/api/answers", json={"question": "Why do you want this role?",
                                         "answer": "Alice's reason."}).json()
    aid = a["id"]

    assert bob.get("/api/answers").json() == []
    assert bob.get(f"/api/answers/{aid}").status_code == 404
    assert bob.patch(f"/api/answers/{aid}", json={"answer": "hijack"}).status_code == 404
    assert bob.post(f"/api/answers/{aid}/versions/1/restore").status_code == 404
    assert bob.delete(f"/api/answers/{aid}").status_code == 404
    assert bob.get("/api/answers/suggest", params={"question": "Why this role?"}).json() == []

    assert alice.get(f"/api/answers/{aid}").json()["answer"] == "Alice's reason."


def test_ai_provider_settings_are_private(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    alice.put("/api/ai/providers/anthropic_api/api-key", json={"api_key": "sk-test-alice-0001"})
    alice.put("/api/ai/providers/anthropic_api", json={"enabled": True})
    alice.put("/api/ai/settings", json={"allow_fallback": True, "allow_paid_fallback": True})

    assert all(p["config"] is None for p in bob.get("/api/ai/providers").json())
    assert bob.get("/api/ai/settings").json()["allow_fallback"] is False
    assert bob.get("/api/ai/usage").json() == {"providers": [], "recent": [], "switches": []}
    # Bob removing "his" key never touches Alice's.
    bob.delete("/api/ai/providers/anthropic_api/api-key")
    anth = next(p for p in alice.get("/api/ai/providers").json() if p["kind"] == "anthropic_api")
    assert anth["config"]["has_api_key"] is True and anth["config"]["enabled"] is True
    # Bob's test run can't use Alice's provider.
    assert bob.post("/api/ai/test-run").status_code == 409


def test_api_key_ciphertext_is_bound_to_its_owner(app):
    from sqlalchemy import select

    from app.models.ai import AIProviderConfig
    from app.services.ai import service as ai

    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    alice.put("/api/ai/providers/openai_api/api-key", json={"api_key": "sk-test-alice-0002"})
    bob.put("/api/ai/providers/openai_api/api-key", json={"api_key": "sk-test-bob-00003"})
    with app.state.sessionmaker() as db:
        a_cfg, b_cfg = db.scalars(select(AIProviderConfig).order_by(AIProviderConfig.created_at)).all()
        # Copying Alice's ciphertext into Bob's row yields nothing usable.
        b_cfg.api_key_ciphertext = a_cfg.api_key_ciphertext
        assert ai.decrypt_api_key(app.state.secret_box, b_cfg) is None
        assert ai.decrypt_api_key(app.state.secret_box, a_cfg) == "sk-test-alice-0002"


def test_users_only_see_jobs_from_boards_they_follow(app):
    from tests.discovery_fixtures import FakeBoards

    app.state.discovery_transport = FakeBoards().transport()
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    h = {"Origin": "http://localhost:3000"}
    src = alice.post("/api/jobs/sources", json={"kind": "greenhouse", "identifier": "examplelabs"},
                     headers=h).json()
    alice.post(f"/api/jobs/sources/{src['id']}/fetch", headers=h)
    job_id = alice.get("/api/jobs").json()["items"][0]["id"]

    assert bob.get("/api/jobs").json()["total"] == 0
    assert bob.get(f"/api/jobs/{job_id}").status_code == 404
    assert bob.get("/api/jobs/sources").json() == []
    # Bob can't fetch, toggle or delete Alice's source.
    assert bob.post(f"/api/jobs/sources/{src['id']}/fetch", headers=h).status_code == 404
    assert bob.patch(f"/api/jobs/sources/{src['id']}", json={"enabled": False},
                     headers=h).status_code == 404
    assert bob.delete(f"/api/jobs/sources/{src['id']}", headers=h).status_code == 404
    assert alice.get("/api/jobs/sources").json()[0]["enabled"] is True
    assert alice.get("/api/jobs").json()["total"] == 2


def test_job_preferences_are_private(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    h = {"Origin": "http://localhost:3000"}
    alice.put("/api/jobs/preferences", json={"keywords": ["intern"], "max_age_days": 7},
              headers=h)
    assert bob.get("/api/jobs/preferences").json()["keywords"] == []
    assert alice.get("/api/jobs/preferences").json()["keywords"] == ["intern"]


def test_job_matches_are_private_per_user(app):
    import httpx

    from tests.test_matches_api import H, follow, handler, setup_user

    app.state.discovery_transport = httpx.MockTransport(handler)
    alice, bob = make_client(app), make_client(app)
    ids = setup_user(alice, "alice@example.com")
    jid = ids["Senior Accountant"]
    register(bob, "bob@example.com")
    # Bob doesn't follow the board: the job doesn't exist for him.
    assert bob.get(f"/api/matches/{jid}").status_code == 404
    assert bob.put(f"/api/matches/{jid}/state", json={"state": "dismissed"},
                   headers=H).status_code == 404
    assert bob.post(f"/api/matches/{jid}/ai-score", headers=H).status_code == 404
    # Once Bob follows the same board, he gets his own match, independent of Alice's.
    alice.put(f"/api/matches/{jid}/state", json={"state": "saved"}, headers=H)
    follow(bob)
    bob.post("/api/matches/refresh", headers=H)
    assert bob.get(f"/api/matches/{jid}").json()["state"] == "new"
    bob.put(f"/api/matches/{jid}/state", json={"state": "dismissed"}, headers=H)
    assert alice.get(f"/api/matches/{jid}").json()["state"] == "saved"
    assert alice.get("/api/jobs?saved_only=true").json()["total"] == 1
    assert bob.get("/api/jobs?saved_only=true").json()["total"] == 0


def test_application_drafts_events_and_screenshots_are_private(app, monkeypatch):
    import uuid

    from app.services.applications import browser
    from tests.discovery_fixtures import FakeBoards
    from tests.test_jobs_api import H, add, fetch

    app.state.discovery_transport = FakeBoards().transport()
    alice, bob, logged_out = make_client(app), make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    fetch(alice, add(alice, "ashby")["id"])
    job_id = alice.get("/api/jobs").json()["items"][0]["id"]
    prepare = f"/api/applications/by-job/{job_id}"
    assert bob.post(prepare, headers=H).status_code == 404
    application_id = alice.post(prepare, headers=H).json()["id"]
    path = f"/api/applications/{application_id}"

    monkeypatch.setattr(browser, "run_preview", lambda *args: browser.PreviewResult(b"image", [], False))
    run = {"request_id": str(uuid.uuid4())}
    assert alice.post(f"{path}/dry-run", headers=H, json=run).json()["status"] == "preview_ready"
    assert bob.get("/api/applications").json() == []
    assert bob.get(path).status_code == 404
    assert bob.get(f"{path}/screenshot").status_code == 404
    assert bob.post(f"{path}/dry-run", headers=H, json=run).status_code == 404
    assert logged_out.get(f"{path}/screenshot").status_code == 401

    add(bob, "ashby")
    bob_draft = bob.post(prepare, headers=H).json()
    assert bob_draft["id"] != application_id
    assert [event["status"] for event in bob_draft["events"]] == ["draft"]
    assert alice.get(f"{path}/screenshot").content == b"image"


def test_clarifications_and_evidence_are_private(app):
    import json

    from app.services.ai.base import ProviderKind
    from tests.test_ai_api import _fake_router
    from tests.test_clarifications import EVIDENCE, QUESTION, action, ask, knowledge, prepare
    from tests.test_jobs_api import H, add

    alice, bob = make_client(app), make_client(app)
    application = prepare(alice, app)
    register(bob, "bob@example.com")
    add(bob, "greenhouse")
    bob_app = bob.post(f"/api/applications/by-job/{application['job_id']}", headers=H).json()
    item = ask(alice, application)
    assert bob.get("/api/clarifications").json() == []
    assert bob.get(f"/api/clarifications?application_id={application['id']}").json() == []
    assert bob.post(
        f"/api/clarifications/by-application/{application['id']}",
        json={"question": QUESTION}, headers=H,
    ).status_code == 404
    assert action(bob, item, "suggest").status_code == 404
    assert action(bob, item, "approve", {"answer": EVIDENCE}).status_code == 404
    assert action(bob, item, "skip").status_code == 404

    knowledge(alice, "alice-widget.md", f"# Widget project\n{EVIDENCE}")
    knowledge(bob, "bob-widget.md", "# Widget project\nI built a widget test harness.")
    fake = _fake_router(app, {ProviderKind.LOCAL: [{"passage_ids": [0]}]})[ProviderKind.LOCAL]
    bob.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)
    bob_item = ask(bob, bob_app)
    result = action(bob, bob_item, "suggest").json()
    assert result["suggestion"] == "I built a widget test harness."
    assert EVIDENCE not in json.dumps(fake.requests[0].untrusted_context)
    assert alice.get("/api/clarifications").json()[0]["status"] == "pending"


def test_career_credentials_and_vault_audit_are_isolated(app):
    from sqlalchemy import select

    from app.models.credential import CareerAccount
    from tests.test_credentials import LOGIN, create_account

    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    alice_account = create_account(alice, LOGIN)
    path = f"/api/credentials/{alice_account['id']}"
    assert bob.get("/api/credentials").json() == []
    assert bob.get("/api/credentials/audit").json() == []
    assert bob.post(f"{path}/reveal").status_code == 404
    assert bob.patch(path, json={"company": "Changed"}).status_code == 404
    assert bob.delete(path).status_code == 404
    bob_account = create_account(bob, LOGIN)

    with app.state.sessionmaker() as db:
        accounts = {str(row.id): row for row in db.scalars(select(CareerAccount))}
        accounts[bob_account["id"]].credential_ciphertext = accounts[alice_account["id"]].credential_ciphertext
        db.commit()
    assert bob.post(f"/api/credentials/{bob_account['id']}/reveal").status_code == 503
    assert alice.post(f"{path}/reveal").status_code == 200


def test_email_oauth_states_and_connections_are_private(app):
    from urllib.parse import parse_qs

    import httpx
    from pydantic import SecretStr

    from tests.test_email_oauth import FakeOAuth, begin, callback

    fake = FakeOAuth()
    app.state.settings.gmail_client_id = "practice-gmail"
    app.state.settings.gmail_client_secret = SecretStr("synthetic-oauth-client-value")
    app.state.email_transport = httpx.MockTransport(fake.handle)
    alice, bob, same_user = make_client(app), make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    assert same_user.post(
        "/api/auth/login", json={"email": "alice@example.com", "password": "correct-horse-battery"},
    ).status_code == 200
    state = parse_qs(begin(alice, "gmail").query)["state"][0]
    assert callback(bob, "gmail", state).headers["location"].endswith("invalid_state")
    assert callback(same_user, "gmail", state).headers["location"].endswith("invalid_state")
    assert not fake.requests
    assert callback(alice, "gmail", state).headers["location"].endswith("connected")
    assert bob.get("/api/email").json()[0]["connection"] is None
    assert bob.post("/api/email/gmail/check").status_code == 404
    assert bob.delete("/api/email/gmail").status_code == 404


def test_practice_portal_accounts_and_sessions_are_owner_scoped(app):
    from sqlalchemy import select

    from app.models.portal import PortalSession
    from tests.test_portal_practice import run

    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    alice_session = run(alice, True)
    assert alice_session["status"] == "signed_in"
    assert bob.get("/api/portal/practice").json()["status"] == "not_started"
    assert bob.get("/api/credentials").json() == []
    assert run(bob)["status"] == "authorization_required"
    bob_session = run(bob, True)
    assert bob_session["status"] == "signed_in"
    assert bob_session["account_id"] != alice_session["account_id"]

    with app.state.sessionmaker() as db:
        records = {str(row.account_id): row for row in db.scalars(select(PortalSession))}
        records[bob_session["account_id"]].state_ciphertext = records[alice_session["account_id"]].state_ciphertext
        db.commit()
    # A copied ciphertext cannot resume the other user's browser state.
    assert run(bob)["status"] == "signed_in"
    assert run(alice)["status"] == "reused"


def test_credential_exports_contain_only_the_owners_logins(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    alice.post("/api/credentials", json={"domain": "careers.example.com", "company": "Example",
                                         "username": "alice@example.com", "password": "pw-a"})
    bob.post("/api/credentials", json={"domain": "jobs.example.org", "company": "Sample",
                                       "username": "bob@example.org", "password": "pw-b"})
    text = bob.post("/api/credentials/export/csv",
                    json={"flavor": "generic", "acknowledge_plaintext": True}).text
    assert "bob@example.org" in text and "pw-b" in text
    assert "alice@example.com" not in text and "pw-a" not in text


def test_automation_settings_tasks_and_pause_are_owner_scoped(app):
    from app.services.automation import queue

    alice, bob = make_client(app), make_client(app)
    alice_id = register(alice, "alice@example.com")["id"]
    register(bob, "bob@example.com")
    alice.put("/api/automation/settings", json={"enabled": True, "ai_daily_limit": 7})
    alice.post("/api/automation/run-now")

    assert bob.get("/api/automation/tasks").json() == []
    bob_status = bob.get("/api/automation/status").json()
    assert bob_status["settings"]["enabled"] is False and bob_status["task_counts"] == {}
    assert bob_status["settings"]["ai_daily_limit"] == 10

    # Bob pausing his own automation does not hold up Alice's queue.
    bob.post("/api/automation/pause")
    assert alice.get("/api/automation/status").json()["settings"]["paused"] is False
    with app.state.sessionmaker() as db:
        task = queue.claim(db, 60)
        assert task is not None and str(task.user_id) == alice_id


def test_reports_and_report_settings_are_owner_scoped(app):
    import uuid

    from app.models.report import Report
    from app.services.automation import queue

    alice, bob = make_client(app), make_client(app)
    a = register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    with app.state.sessionmaker() as db:
        report = Report(
            user_id=uuid.UUID(a["id"]),
            kind="daily",
            report_key="k",
            period_start=queue.now(),
            period_end=queue.now(),
            subject="s",
            body_text="alice's report",
            content={},
        )
        db.add(report)
        db.commit()
        rid = report.id
    assert bob.get("/api/reports").json() == []
    assert bob.get(f"/api/reports/{rid}").status_code == 404
    assert alice.get(f"/api/reports/{rid}").json()["body_text"] == "alice's report"
    assert bob.get("/api/reports/settings").json()["unread"] == 0
    alice.put("/api/reports/settings", json={"daily_report": True, "timezone": "Asia/Tokyo"})
    assert bob.get("/api/reports/settings").json()["settings"]["timezone"] == "UTC"


def test_recruitment_messages_and_mailboxes_are_owner_scoped(app):
    from tests.test_recruitment import connect, install_mailbox, setup_user

    mailbox = install_mailbox(app)

    alice, bob = make_client(app), make_client(app)
    a = setup_user(alice, app, "alice@example.com")
    b = setup_user(bob, app, "bob@example.com")
    connect(app, a["user_id"])
    assert alice.post("/api/recruitment/sync").json()["stored"] == 3

    # Bob has no tracked mailbox: his sync reads nothing, and he sees none of Alice's mail.
    calls = len(mailbox.requests)
    assert bob.post("/api/recruitment/sync").json()["fetched"] == 0
    assert len(mailbox.requests) == calls
    assert bob.get("/api/recruitment/messages").json() == []
    assert bob.get("/api/recruitment/deadlines").json() == []
    assert bob.get("/api/recruitment/status").json() == {"mailboxes": [], "unreviewed": 0}

    message = alice.get("/api/recruitment/messages").json()[0]
    assert bob.patch(f"/api/recruitment/messages/{message['id']}",
                     json={"reviewed": True}).status_code == 404
    # Alice can't link her mail to Bob's application.
    assert alice.patch(f"/api/recruitment/messages/{message['id']}",
                       json={"application_id": b["application"]["id"]}).status_code == 404
    assert bob.delete("/api/recruitment/messages").json() == {"deleted": 0}
    assert len(alice.get("/api/recruitment/messages").json()) == 3
    assert bob.get("/api/applications").json()[0]["recruitment_status"] is None
