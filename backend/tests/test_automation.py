"""Background automation: the Postgres queue, the scheduler, task handlers and the API."""

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.models.application import Application
from app.models.automation import TaskRun
from app.models.matching import JobMatch
from app.services.ai.base import ProviderKind
from app.services.automation import queue, service, tasks
from app.services.automation.schemas import AutomationSettingsIn
from app.services.automation.tasks import TaskError, WorkerContext
from app.worker import run_one, run_pending
from tests.conftest import ORIGIN, make_client, register
from tests.test_ai_api import _fake_router
from tests.test_jobs_api import add
from tests.test_matches_api import handler, setup_user

H = {"Origin": ORIGIN}


@pytest.fixture(autouse=True)
def boards(app):
    app.state.discovery_transport = httpx.MockTransport(handler)


def ctx_for(app, **overrides) -> WorkerContext:
    settings = app.state.settings.model_copy(update=overrides)
    return WorkerContext(
        settings=settings,
        ai_router=app.state.ai_router,
        storage=app.state.storage,
        discovery_transport=httpx.MockTransport(handler),
    )


def user_id(app, email: str) -> uuid.UUID:
    from app.models.user import User

    with app.state.sessionmaker() as db:
        return db.scalars(select(User.id).where(User.email == email)).one()


def all_tasks(app, uid: uuid.UUID) -> list[TaskRun]:
    with app.state.sessionmaker() as db:
        return list(
            db.scalars(select(TaskRun).where(TaskRun.user_id == uid).order_by(TaskRun.created_at))
        )


def enable(client, **fields) -> dict:
    res = client.put("/api/automation/settings", json={"enabled": True, **fields}, headers=H)
    assert res.status_code == 200, res.text
    return res.json()


# --- queue ---------------------------------------------------------------------------


def test_enqueue_is_idempotent_and_claim_skips_locked_rows(app, client):
    uid = uuid.UUID(register(client, "ada@example.com")["id"])
    with app.state.sessionmaker() as db:
        assert queue.enqueue(db, uid, "discover", "k1") is True
        assert queue.enqueue(db, uid, "discover", "k1") is False
        assert queue.enqueue(db, uid, "discover", "k2") is True
        db.commit()

    with app.state.sessionmaker() as locker, app.state.sessionmaker() as worker:
        # Another worker holds the oldest task mid-transaction.
        held = locker.scalars(
            select(TaskRun).where(TaskRun.idempotency_key == "k1").with_for_update()
        ).one()
        got = queue.claim(worker, lease_seconds=60)
        assert got is not None and got.idempotency_key == "k2"
        assert got.state == "running" and got.attempts == 1 and got.lease_expires_at
        assert queue.claim(worker, lease_seconds=60) is None  # k1 is locked, k2 taken
        assert held.state == "queued"
        locker.rollback()


def test_failure_backs_off_then_fails_for_good(app, client):
    uid = uuid.UUID(register(client, "ada@example.com")["id"])
    with app.state.sessionmaker() as db:
        queue.enqueue(db, uid, "discover", "k", max_attempts=2)
        db.commit()
        task = queue.claim(db, 60)
        queue.fail(db, task, "boom", retry=True)
        assert task.state == "queued" and task.last_error == "boom"
        assert task.scheduled_for > queue.now() + timedelta(seconds=90)  # 2 minutes
        assert queue.claim(db, 60) is None  # not due yet

        task.scheduled_for = queue.now()
        db.commit()
        task = queue.claim(db, 60)
        assert task.attempts == 2
        queue.fail(db, task, "boom again", retry=True)
        assert task.state == "failed" and task.finished_at is not None

        queue.enqueue(db, uid, "discover", "k-no-retry")
        db.commit()
        task = queue.claim(db, 60)
        queue.fail(db, task, "won't help", retry=False)
        assert task.state == "failed" and task.attempts == 1


def test_expired_leases_are_recovered(app, client):
    uid = uuid.UUID(register(client, "ada@example.com")["id"])
    with app.state.sessionmaker() as db:
        queue.enqueue(db, uid, "discover", "a")
        queue.enqueue(db, uid, "discover", "b", max_attempts=1)
        db.commit()
        first, second = queue.claim(db, 60), queue.claim(db, 60)
        for t in (first, second):
            t.lease_expires_at = queue.now() - timedelta(seconds=1)
        db.commit()
        assert queue.recover_expired(db) == 2
        db.refresh(first)
        db.refresh(second)
        assert first.state == "queued" and "worker stopped" in first.last_error
        assert second.state == "failed"  # no attempts left


def test_pause_blocks_claims_per_user_and_globally(app, client):
    register(client, "ada@example.com")
    enable(client)
    uid = user_id(app, "ada@example.com")
    with app.state.sessionmaker() as db:
        queue.enqueue(db, uid, "discover", "k")
        db.commit()

    assert client.post("/api/automation/pause", headers=H).json()["paused"] is True
    assert run_one(ctx_for(app), app.state.sessionmaker) is False
    assert all_tasks(app, uid)[0].state == "queued"  # kept, not lost

    client.post("/api/automation/resume", headers=H)
    # The global switch (AUTOMATION_PAUSED) stops every worker.
    assert run_one(ctx_for(app, automation_paused=True), app.state.sessionmaker) is False
    assert run_one(ctx_for(app), app.state.sessionmaker) is True


def test_a_pause_pressed_mid_task_stops_the_next_step(app, client):
    setup_user(client)
    enable(client)
    uid = user_id(app, "ada@example.com")
    with app.state.sessionmaker() as db:
        queue.enqueue(db, uid, "discover", "k")
        db.commit()
        task = queue.claim(db, 60)
        with app.state.sessionmaker() as other:
            service.set_paused(other, uid, True)
        with pytest.raises(TaskError) as err:
            tasks.discover(ctx_for(app), db, task)
        assert err.value.retry is False and "paused" in str(err.value)


# --- scheduler -----------------------------------------------------------------------


def test_tick_queues_once_per_slot_and_skips_paused_or_disabled(app):
    alice, bob, carol = make_client(app), make_client(app), make_client(app)
    for c, email in (
        (alice, "alice@example.com"),
        (bob, "bob@example.com"),
        (carol, "carol@example.com"),
    ):
        register(c, email)
    enable(alice, discovery_interval_minutes=360)
    enable(bob)
    bob.post("/api/automation/pause", headers=H)
    carol.get("/api/automation/status")  # settings row exists, automation off

    at = queue.now()
    with app.state.sessionmaker() as db:
        assert service.tick(db, at) == 1
        assert service.tick(db, at) == 0  # next run is 6 hours away
        prefs = service.get_settings(db, user_id(app, "alice@example.com"))
        prefs.next_discovery_at = None  # e.g. two workers racing on the same slot
        db.commit()
        assert service.tick(db, at) == 0  # same slot key: no duplicate
        assert service.tick(db, at + timedelta(hours=6)) == 1

    assert all_tasks(app, user_id(app, "bob@example.com")) == []
    assert all_tasks(app, user_id(app, "carol@example.com")) == []


def test_turning_automation_off_cancels_queued_work(app, client):
    register(client, "ada@example.com")
    enable(client)
    client.post("/api/automation/run-now", headers=H)
    client.put("/api/automation/settings", json={"enabled": False}, headers=H)
    states = [t["state"] for t in client.get("/api/automation/tasks").json()]
    assert states == ["cancelled"]


# --- handlers ------------------------------------------------------------------------


def test_pipeline_discovers_matches_and_ai_scores_within_the_daily_limit(app, client):
    setup_user(client)
    client.put("/api/jobs/preferences", json={"min_score": 0}, headers=H)
    fakes = _fake_router(
        app,
        {
            ProviderKind.LOCAL: [
                {
                    "score": 80,
                    "summary": "Fine.",
                    "recommendation": "good_match",
                    "gaps": [],
                    "strengths": [],
                }
            ]
            * 3
        },
    )
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)
    enable(client, auto_ai_score=True, ai_daily_limit=2)
    assert client.post("/api/automation/run-now", headers=H).json()["queued"] is True

    assert run_pending(ctx_for(app), app.state.sessionmaker) == 4
    history = client.get("/api/automation/tasks").json()
    by_kind = {}
    for t in history:
        by_kind.setdefault(t["kind"], []).append(t)
    assert [t["state"] for t in by_kind["discover"]] == ["succeeded"]
    assert by_kind["discover"][0]["result"] == {"sources": 1, "new_jobs": 0, "source_errors": 0}
    assert by_kind["match"][0]["result"]["ai_scores_queued"] == 2
    assert [t["state"] for t in by_kind["ai_score"]] == ["succeeded", "succeeded"]
    assert "prepare_draft" not in by_kind  # off unless asked for
    assert len(fakes[ProviderKind.LOCAL].requests) == 2

    # The limit holds for the rest of the day, however often discovery runs.
    with app.state.sessionmaker() as db:
        queue.enqueue(db, user_id(app, "ada@example.com"), "discover", "again")
        db.commit()
    run_pending(ctx_for(app), app.state.sessionmaker)
    kinds = [t["kind"] for t in client.get("/api/automation/tasks").json()]
    assert kinds.count("ai_score") == 2


def test_ai_scoring_without_a_provider_fails_without_retrying(app, client):
    setup_user(client)
    client.put("/api/jobs/preferences", json={"min_score": 0}, headers=H)
    enable(client, auto_ai_score=True, ai_daily_limit=1)
    client.post("/api/automation/run-now", headers=H)
    run_pending(ctx_for(app), app.state.sessionmaker)
    ai = [t for t in client.get("/api/automation/tasks").json() if t["kind"] == "ai_score"]
    assert len(ai) == 1 and ai[0]["state"] == "failed" and ai[0]["attempts"] == 1


def test_drafts_stop_at_the_preview_and_are_never_submitted(app, client):
    setup_user(client)
    client.put("/api/jobs/preferences", json={"min_score": 0}, headers=H)
    enable(client, prepare_drafts=True, drafts_daily_limit=1)
    client.post("/api/automation/run-now", headers=H)
    run_pending(ctx_for(app), app.state.sessionmaker)

    drafts = [t for t in client.get("/api/automation/tasks").json() if t["kind"] == "prepare_draft"]
    assert len(drafts) == 1 and drafts[0]["state"] == "succeeded", drafts
    assert drafts[0]["result"]["status"] in {"needs_review", "awaiting_answers", "preview_ready"}
    with app.state.sessionmaker() as db:
        statuses = list(db.scalars(select(Application.status)))
    assert len(statuses) == 1 and "submitted" not in statuses

    # A second run doesn't draft the same job again, and the daily limit holds.
    with app.state.sessionmaker() as db:
        queue.enqueue(db, user_id(app, "ada@example.com"), "discover", "again")
        db.commit()
    run_pending(ctx_for(app), app.state.sessionmaker)
    kinds = [t["kind"] for t in client.get("/api/automation/tasks").json()]
    assert kinds.count("prepare_draft") == 1


def test_unknown_or_crashing_tasks_fail_safely(app, client, monkeypatch):
    uid = uuid.UUID(register(client, "ada@example.com")["id"])
    enable(client)
    with app.state.sessionmaker() as db:
        queue.enqueue(db, uid, "mystery", "m")
        db.commit()
    run_one(ctx_for(app), app.state.sessionmaker)
    task = all_tasks(app, uid)[0]
    assert task.state == "failed" and task.last_error == "Unknown task type."

    def explode(*_args):
        raise RuntimeError("secret-internal-detail")

    monkeypatch.setitem(tasks.HANDLERS, "discover", explode)
    with app.state.sessionmaker() as db:
        queue.enqueue(db, uid, "discover", "d")
        db.commit()
    run_one(ctx_for(app), app.state.sessionmaker)
    crashed = [t for t in all_tasks(app, uid) if t.kind == "discover"][0]
    assert crashed.state == "queued" and "secret" not in crashed.last_error


# --- API -----------------------------------------------------------------------------


def test_api_requires_login_and_same_origin(client):
    assert client.get("/api/automation/status").status_code == 401
    register(client, "ada@example.com")
    bad = client.post("/api/automation/pause", headers={"Origin": "https://evil.example"})
    assert bad.status_code == 403


def test_status_settings_and_run_now(client, app):
    register(client, "ada@example.com")
    status = client.get("/api/automation/status").json()
    assert status["settings"]["enabled"] is False and status["settings"]["paused"] is False
    assert status["worker_online"] is False and status["operating_mode"] == "dry_run"
    assert status["globally_paused"] is False

    bad = client.put("/api/automation/settings", json={"ai_daily_limit": 1000}, headers=H)
    assert bad.status_code == 422
    unknown = client.put("/api/automation/settings", json={"submit": True}, headers=H)
    assert unknown.status_code == 422

    on = enable(client, discovery_interval_minutes=720)
    assert on["next_discovery_at"] is not None

    assert client.post("/api/automation/run-now", headers=H).json()["queued"] is True
    assert client.post("/api/automation/run-now", headers=H).json()["queued"] is False
    with app.state.sessionmaker() as db:
        assert service.tick(db) == 0  # the manual run replaced the scheduled one
    client.post("/api/automation/pause", headers=H)
    paused = client.post("/api/automation/run-now", headers=H).json()
    assert paused["queued"] is False and "paused" in paused["message"].lower()

    with app.state.sessionmaker() as db:
        service.heartbeat(db, "test-worker")
    status = client.get("/api/automation/status").json()
    assert status["worker_online"] is True and status["task_counts"] == {"queued": 1}


def test_start_applying_uses_saved_mode_and_queues_one_run(client, app):
    register(client, "start@example.org")
    path = "/api/automation/start"
    body = {"application_instructions": ["Keep answers concise."]}
    assert client.post(path, headers=H, json=body).status_code == 409
    assert client.put("/api/automation/mode", headers=H, json={"mode": "review"}).status_code == 200
    assert client.post(path, headers=H, json=body).status_code == 409
    add(client, "greenhouse")

    response = client.post(path, headers=H, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["queued"]
    assert not client.post(path, headers=H, json=body).json()["queued"]
    status = client.get("/api/automation/status").json()
    assert status["operating_mode"] == "review"
    assert status["settings"]["enabled"] and status["settings"]["prepare_drafts"]
    assert status["settings"]["application_instructions"] == body["application_instructions"]
    assert [task["kind"] for task in client.get("/api/automation/tasks").json()] == ["discover"]

    with make_client(app) as other:
        register(other, "other-start@example.org")
        assert (
            other.get("/api/automation/status").json()["settings"]["application_instructions"] == []
        )
        assert (
            other.put(
                "/api/automation/instructions",
                headers=H,
                json={"application_instructions": ["Use two sentences."]},
            ).status_code
            == 204
        )

    assert (
        client.get("/api/automation/status").json()["settings"]["application_instructions"]
        == body["application_instructions"]
    )


def test_settings_schema_has_no_way_to_turn_on_submission():
    assert "submit" not in " ".join(AutomationSettingsIn.model_fields)


def test_automated_drafts_require_a_verified_posting_in_the_apply_window(app, client):
    from app.models.jobs import Job

    setup_user(client)
    prefs = {"min_score": 0, "apply_within_days": 14}
    assert client.put("/api/jobs/preferences", json=prefs, headers=H).status_code == 200
    enable(client, prepare_drafts=True)
    uid = user_id(app, "ada@example.com")
    with app.state.sessionmaker() as db:
        jobs = {job.title: job for job in db.scalars(select(Job))}
        fresh = jobs["Software Engineer Intern"]
        job_id = fresh.id
        now = queue.now()
        fresh.posted_at = now - timedelta(days=3)
        jobs["Data Engineer Intern"].posted_at = now - timedelta(days=20)
        jobs["Senior Accountant"].posted_date_confidence = "inferred"
        queue.enqueue(db, uid, "match", "test:freshness")
        db.commit()
        task = queue.claim(db, 60)
        assert tasks.match(ctx_for(app), db, task)["drafts_queued"] == 1
        queued = db.scalars(select(TaskRun).where(TaskRun.kind == "prepare_draft")).one()
        assert queued.payload["job_id"] == str(job_id)
        fresh.posted_at = now - timedelta(days=15)
        db.commit()
        with pytest.raises(TaskError, match="apply window") as err:
            tasks.prepare_draft(ctx_for(app), db, queued)
        assert err.value.retry is False
        assert db.scalar(select(Application)) is None


def test_auto_apply_switch_checks_hourly_and_turns_off(client, app):
    register(client, "switch@example.org")
    assert client.put("/api/automation/mode", headers=H, json={"mode": "review"}).status_code == 200
    add(client, "greenhouse")
    body = {"application_instructions": []}
    assert client.post("/api/automation/start", headers=H, json=body).json()["queued"]
    settings = client.get("/api/automation/status").json()["settings"]
    assert settings["enabled"] and settings["discovery_interval_minutes"] == 10

    off = client.post("/api/automation/stop", headers=H)
    assert off.status_code == 200 and "off" in off.json()["message"]
    assert not client.get("/api/automation/status").json()["settings"]["enabled"]
    states = {t["kind"]: t["state"] for t in client.get("/api/automation/tasks").json()}
    assert states["discover"] == "cancelled"


def _borderline(app, client):
    """A fresh "Data Engineer Intern" with a full posting: its title names none of the
    default interests, so the rules score files it under review."""
    from app.models.jobs import Job

    setup_user(client)
    prefs = {"min_score": 0, "keywords": ["software engineer"]}
    assert client.put("/api/jobs/preferences", json=prefs, headers=H).status_code == 200
    enable(client, prepare_drafts=True, drafts_daily_limit=5)
    uid = user_id(app, "ada@example.com")
    with app.state.sessionmaker() as db:
        jobs = {job.title: job for job in db.scalars(select(Job))}
        for title in ("Software Engineer Intern", "Data Engineer Intern"):
            jobs[title].posted_at = queue.now() - timedelta(hours=1)
            jobs[title].posted_date_confidence = "verified"
        data = jobs["Data Engineer Intern"]
        data.description = (
            "Build data pipelines in Python and SQL on AWS. Write tests, use Git, and ship "
            "services behind REST APIs."
        )
        data.description_status = "fetched"
        db.commit()
        return uid, data.id


def _run_match(app, uid):
    with app.state.sessionmaker() as db:
        queue.enqueue(db, uid, "match", f"test:{uuid.uuid4()}")
        db.commit()
        task = queue.claim(db, 60)
        return tasks.match(ctx_for(app), db, task)


def _match_for(db, job_id) -> JobMatch:
    return db.scalar(select(JobMatch).where(JobMatch.job_id == job_id))


def test_borderline_roles_are_scored_by_ai_and_drafted_when_they_reach_the_apply_band(app, client):
    uid, data_job = _borderline(app, client)
    fakes = _fake_router(
        app,
        {
            ProviderKind.LOCAL: [
                {"roles": [{"id": "J1", "score": 88, "reason": "Builds pipelines in Python."}]}
            ]
        },
    )
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)
    result = _run_match(app, uid)
    assert result["relevance_queued"] and result["drafts_queued"] == 1  # the SWE title
    with app.state.sessionmaker() as db:
        m = _match_for(db, data_job)
        assert m.relevance == "review" and m.relevance_by == "rules"
        assert 55 <= m.relevance_score < 75

        task = db.scalars(select(TaskRun).where(TaskRun.kind == "relevance")).one()
        out = tasks.judge_relevance(ctx_for(app), db, task)
        assert out == {"checked": 1, "relevant": 1, "by": "ai", "drafts_queued": 1}
        m = _match_for(db, data_job)
        assert (m.relevance, m.relevance_score, m.relevance_by) == ("relevant", 88, "ai")
        drafted = {
            t.payload["job_id"]
            for t in db.scalars(select(TaskRun).where(TaskRun.kind == "prepare_draft"))
        }
        assert str(data_job) in drafted
    request = fakes[ProviderKind.LOCAL].requests[0]
    assert "Data Engineer Intern" in request.untrusted_context  # postings are marked untrusted
    assert "ada@example.com" not in request.instructions + request.untrusted_context
    # Scored once: an AI score stands until the posting or profile changes.
    assert not _run_match(app, uid)["relevance_queued"]


def test_without_ai_the_rules_score_stands(app, client):
    uid, data_job = _borderline(app, client)
    assert _run_match(app, uid)["relevance_queued"]
    with app.state.sessionmaker() as db:
        task = db.scalars(select(TaskRun).where(TaskRun.kind == "relevance")).one()
        out = tasks.judge_relevance(ctx_for(app), db, task)
        assert out["by"] == "rules" and out["drafts_queued"] == 0
        m = _match_for(db, data_job)
        assert m.relevance == "review" and m.relevance_reason.startswith("Checked by rules")


def test_a_high_score_never_overrides_a_mandatory_requirement(app, client):
    from app.models.jobs import Job

    uid, _ = _borderline(app, client)
    with app.state.sessionmaker() as db:
        job = db.scalar(select(Job).where(Job.title == "Software Engineer Intern"))
        job.description = (
            "Minimum qualifications\nCurrently enrolled in a PhD program in Computer Science."
            "\nPython, Java, Git, algorithms, distributed systems."
        )
        phd_job = job.id
        db.commit()
    assert _run_match(app, uid)["drafts_queued"] == 0
    with app.state.sessionmaker() as db:
        m = _match_for(db, phd_job)
        assert m.eligibility_status == "ineligible"
        degree = next(c for c in m.eligibility if c["check"] == "degree")
        assert degree["result"] == "fail" and "PhD program" in degree["excerpt"]


def test_hardware_titles_score_low_even_when_they_match_keywords(app, client):
    from app.models.jobs import Job

    uid, _ = _borderline(app, client)
    with app.state.sessionmaker() as db:
        job = db.scalar(select(Job).where(Job.title == "Software Engineer Intern"))
        job.title = "Electrical Design and Embedded Software Engineer Intern"
        job.description = "Design circuit boards and PCB layouts; some MATLAB scripting."
        hardware_job = job.id
        db.commit()
    assert _run_match(app, uid)["drafts_queued"] == 0
    with app.state.sessionmaker() as db:
        m = _match_for(db, hardware_job)
        assert m.relevance == "not_relevant" and "hardware" in m.relevance_reason
