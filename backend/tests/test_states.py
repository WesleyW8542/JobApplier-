"""Milestone 20: the application state machine, duplicate postings and submissions whose
outcome is unknown. Synthetic data only; nothing leaves the machine."""

import uuid

import pytest
from sqlalchemy import select

from app.models.application import Application, ApplicationEvent
from app.models.jobs import Job, JobSourceRef
from app.services.applications import service as applications
from app.services.applications import states
from app.services.applications.ats import engine
from app.services.applications.ats.targets import posting_key
from app.services.applications.states import Status
from app.services.recruitment import service as recruitment
from app.worker import run_pending
from tests.test_automation import ctx_for
from tests.test_jobs_api import H
from tests.test_production import ready_profile, set_mode

# --- the transition table ----------------------------------------------------------------


class _FakeDb:
    def __init__(self) -> None:
        self.info: dict = {}
        self.new: list = []

    def add(self, obj) -> None:
        self.new.append(obj)


def _app(status: str) -> Application:
    return Application(id=uuid.uuid4(), user_id=uuid.uuid4(), job_id=uuid.uuid4(), status=status)


@pytest.mark.parametrize(
    ("start", "to"),
    [
        (Status.DRAFT, Status.SUBMITTED),  # nothing is submitted without a run
        (Status.DRAFT, Status.SUBMITTING),  # only a reviewed preview is approved
        (Status.SUBMITTED, Status.DRAFT),  # a submission is final
        (Status.SUBMITTED, Status.SUBMITTING),
        (Status.CONFIRMING, Status.PREVIEW_READY),  # pressed: never back to a retryable state
        (Status.CONFIRMING, Status.FILLING),
        (Status.SUBMISSION_UNVERIFIED, Status.SUBMITTING),  # never retried on its own
        (Status.SUBMISSION_UNVERIFIED, Status.PREVIEW_READY),
        (Status.PREVIEW_READY, Status.CONFIRMING),  # Submit is pressed only while filling
    ],
)
def test_illegal_transitions_are_refused(start, to):
    application = _app(start)
    with pytest.raises(states.IllegalTransition):
        states.move(_FakeDb(), application, to)
    assert application.status == start


def test_allowed_transitions_record_one_event_each():
    db, application = _FakeDb(), _app(Status.PREVIEW_READY)
    states.move(db, application, Status.SUBMITTING, detail="queued")
    states.move(db, application, Status.FILLING)
    states.move(db, application, Status.CONFIRMING)
    states.move(db, application, Status.CONFIRMING)  # no change: no event
    assert [e.status for e in db.new] == ["submitting", "filling", "confirming"]
    assert application.status_detail == "queued"  # kept unless a new one is given
    with pytest.raises(ValueError):
        states.mark_submitted(db, application, evidence=" ")  # never without evidence
    states.mark_submitted(db, application, evidence="The employer's page said: 'Thanks'")
    assert application.status == "submitted" and application.submitted_at is not None


def test_every_status_has_transitions_and_a_stage():
    assert set(states.ALLOWED) == set(Status) == set(states.STAGES)
    assert states.stage("needs_action", "sign_in") == "authentication_required"
    assert states.stage("needs_action", "captcha") == "action_required"
    assert states.stage("filling") == "completing_form"
    assert states.stage("submission_unverified") == "submission_unverified"


# --- posting identity --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (
            "https://boards.greenhouse.io/Acme/jobs/123?gh_src=list",
            "https://job-boards.greenhouse.io/acme/jobs/123",
        ),
        ("https://jobs.lever.co/acme/abc-1", "https://jobs.lever.co/acme/ABC-1/apply"),
        (
            # One requisition listed under two locations.
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/New-York/SWE-Intern_R123",
            "https://acme.wd5.myworkdayjobs.com/Careers/job/Austin-TX/Software-Intern_R123/apply",
        ),
        (
            "https://www.example.com/careers/job/?gh_jid=55&utm_source=x",
            "https://example.com/careers/job?gh_jid=55",
        ),
    ],
)
def test_the_same_posting_has_one_key(a, b):
    assert posting_key(a) == posting_key(b) is not None


def test_different_postings_have_different_keys():
    keys = {
        posting_key("https://job-boards.greenhouse.io/acme/jobs/123"),
        posting_key("https://job-boards.greenhouse.io/acme/jobs/124"),
        posting_key("https://job-boards.greenhouse.io/other/jobs/123"),
        posting_key("https://acme.wd5.myworkdayjobs.com/Careers/job/NY/SWE-Intern_R124"),
        posting_key("https://example.com/careers/job?gh_jid=56"),
    }
    assert len(keys) == 5
    assert posting_key("not a url") is None and posting_key(None) is None


def test_the_same_posting_from_another_list_is_one_application(client, app):
    ids = ready_profile(client, app)
    with app.state.sessionmaker() as db:
        job = db.get(Job, uuid.UUID(ids["Software Engineer Intern"]))
        ref = db.scalars(select(JobSourceRef).where(JobSourceRef.job_id == job.id)).first()
        copy = Job(
            fingerprint=uuid.uuid4().hex,
            company=job.company,
            title=f"{job.title} (Summer)",
            location=job.location,
            application_url=job.application_url + "?utm_source=another-list",
            description=job.description,
        )
        db.add(copy)
        db.flush()
        db.add(
            JobSourceRef(
                job_id=copy.id,
                source=ref.source,
                board=ref.board,
                source_job_id="copy-of-" + ref.source_job_id,
                url=copy.application_url,
            )
        )
        db.commit()
        copy_id = copy.id

    first = client.post(f"/api/applications/by-job/{job.id}", headers=H)
    assert first.status_code == 200, first.text
    second = client.post(f"/api/applications/by-job/{copy_id}", headers=H)
    assert second.status_code == 409 and "already have an application" in second.json()["detail"]
    with app.state.sessionmaker() as db:
        assert db.scalar(select(Application.posting_key)) == posting_key(job.application_url)
        assert len(db.scalars(select(Application)).all()) == 1


# --- submissions whose outcome is unknown ------------------------------------------------


@pytest.fixture
def live_ready(client, app, monkeypatch):
    """A live (employer) preview, ready to submit, served from the local copy of the form."""
    ids = ready_profile(client, app, remember_age=True)
    original_router = engine._router

    def local_form(target, live, replica, *, submit=False, scope=None):
        return original_router(target, False, replica)

    monkeypatch.setattr(engine, "_router", local_form)
    app.state.settings.employer_submission = True
    assert set_mode(client, "review").status_code == 200
    draft = client.post(f"/api/applications/by-job/{ids['Software Engineer Intern']}", headers=H)
    path = f"/api/applications/{draft.json()['id']}"
    preview = client.post(f"{path}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())})
    assert preview.json()["status"] == "preview_ready" and preview.json()["live_preview_ready"]
    return path


def _submit(client, path):
    res = client.post(
        f"{path}/submit",
        headers=H,
        json={"request_id": str(uuid.uuid4()), "confirm": True, "target": "employer"},
    )
    assert res.json()["status"] == "submitting", res.text
    return res


def _presses(monkeypatch) -> list[int]:
    """Count presses of the form's Submit button."""
    presses: list[int] = []
    original = engine._drive

    def counting(*args, **kwargs):
        pressing = kwargs.get("pressing") or (args[10] if len(args) > 10 else None)

        def counted():
            presses.append(1)
            if pressing:
                pressing()

        if "pressing" in kwargs:
            kwargs["pressing"] = counted
            return original(*args, **kwargs)
        return original(*args[:10], counted)

    monkeypatch.setattr(engine, "_drive", counting)
    return presses


def test_an_unconfirmed_live_submission_waits_for_the_user(client, app, live_ready, monkeypatch):
    presses = _presses(monkeypatch)
    monkeypatch.setattr(engine, "_wait_for_text", lambda *a, **k: None)  # no confirmation page
    _submit(client, live_ready)
    run_pending(ctx_for(app), app.state.sessionmaker)
    state = client.get(live_ready).json()
    assert state["status"] == "submission_unverified" and state["stage"] == "submission_unverified"
    assert state["submitted_at"] is None and len(presses) == 1
    assert "didn't show a confirmation" in state["status_detail"]

    # Nothing sends it again: not a preview, not a new approval, not the worker.
    rerun = client.post(f"{live_ready}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())})
    assert rerun.json()["status"] == "submission_unverified"
    again = client.post(
        f"{live_ready}/submit",
        headers=H,
        json={"request_id": str(uuid.uuid4()), "confirm": True, "target": "employer"},
    )
    assert again.json()["status"] == "submission_unverified"
    run_pending(ctx_for(app), app.state.sessionmaker)
    assert len(presses) == 1
    assert client.delete(live_ready, headers=H).status_code == 409  # can't be dismissed

    resolved = client.post(f"{live_ready}/resolve", headers=H, json={"arrived": True})
    assert resolved.status_code == 200, resolved.text
    sent = resolved.json()
    assert sent["status"] == "submitted" and sent["submitted_at"]
    assert sent["confirmation_evidence"] == "You confirmed the employer received it."
    assert client.post(f"{live_ready}/resolve", headers=H, json={"arrived": True}).status_code == 409


def test_a_submission_that_did_not_arrive_needs_a_new_preview(client, app, live_ready, monkeypatch):
    monkeypatch.setattr(engine, "_wait_for_text", lambda *a, **k: None)
    _submit(client, live_ready)
    run_pending(ctx_for(app), app.state.sessionmaker)
    res = client.post(f"{live_ready}/resolve", headers=H, json={"arrived": False})
    state = res.json()
    assert state["status"] == "draft" and not state["live_preview_ready"]
    assert state["submitted_at"] is None and state["submitted_by"] is None
    statuses = [e["status"] for e in state["events"]]
    assert statuses[-3:] == ["confirming", "submission_unverified", "draft"]


def test_a_crash_after_pressing_submit_is_never_retried(client, app, live_ready, monkeypatch):
    """The worker dies while waiting for the confirmation. The retried task finds the
    committed ``confirming`` state and never presses Submit again."""
    presses = _presses(monkeypatch)

    def crash(*args, **kwargs):
        raise RuntimeError("worker died")

    monkeypatch.setattr(engine, "_wait_for_text", crash)
    application_id = uuid.UUID(live_ready.rsplit("/", 1)[1])
    _submit(client, live_ready)
    with app.state.sessionmaker() as db:
        user_id = db.get(Application, application_id).user_id
    ctx = ctx_for(app)
    with app.state.sessionmaker() as db, pytest.raises(RuntimeError):
        applications.perform_submit(
            db, user_id, application_id, ctx.storage, None, live=True, by="user"
        )
    with app.state.sessionmaker() as db:
        assert db.get(Application, application_id).status == "confirming"  # committed
    with app.state.sessionmaker() as db:
        detail = applications.perform_submit(
            db, user_id, application_id, ctx.storage, None, live=True, by="user"
        )
    assert detail.status == "submission_unverified" and len(presses) == 1
    assert detail.submitted_by == "user" and detail.submission_target == "employer"


def test_a_crash_before_pressing_submit_returns_to_review(client, app, live_ready, monkeypatch):
    application_id = uuid.UUID(live_ready.rsplit("/", 1)[1])
    _submit(client, live_ready)
    with app.state.sessionmaker() as db:
        application = db.get(Application, application_id)
        states.move(db, application, Status.FILLING)  # as if a run died mid-form
        db.commit()
        user_id = application.user_id
    with app.state.sessionmaker() as db:
        detail = applications.perform_submit(
            db, user_id, application_id, ctx_for(app).storage, None, live=True, by="user"
        )
    assert detail.status == "preview_ready" and "stopped before pressing" in detail.status_detail
    assert detail.submitted_at is None


def test_a_run_that_lost_the_application_never_presses_submit(client, app, live_ready, monkeypatch):
    """Compare-and-set before pressing: if anything moved the application on while the form
    was being filled, the run stops before Submit."""
    presses: list[int] = []
    application_id = uuid.UUID(live_ready.rsplit("/", 1)[1])
    original = engine._drive

    def interfere(*args, **kwargs):
        pressing = kwargs["pressing"] if "pressing" in kwargs else args[10]

        def meanwhile():
            with app.state.sessionmaker() as other:
                row = other.get(Application, application_id)
                states.move(other, row, Status.PREVIEW_READY, detail="Moved on by another run.")
                other.commit()
            pressing()
            presses.append(1)

        if "pressing" in kwargs:
            kwargs["pressing"] = meanwhile
            return original(*args, **kwargs)
        return original(*args[:10], meanwhile)

    monkeypatch.setattr(engine, "_drive", interfere)
    _submit(client, live_ready)
    with app.state.sessionmaker() as db:
        user_id = db.get(Application, application_id).user_id
    with app.state.sessionmaker() as db, pytest.raises(states.IllegalTransition):
        applications.perform_submit(
            db, user_id, application_id, ctx_for(app).storage, None, live=True, by="user"
        )
    assert presses == []
    assert client.get(live_ready).json()["status"] == "preview_ready"


def test_a_confirmation_email_settles_an_unverified_submission(client, app, live_ready, monkeypatch):
    monkeypatch.setattr(engine, "_wait_for_text", lambda *a, **k: None)
    _submit(client, live_ready)
    run_pending(ctx_for(app), app.state.sessionmaker)
    application_id = uuid.UUID(live_ready.rsplit("/", 1)[1])
    with app.state.sessionmaker() as db:
        application = db.get(Application, application_id)
        pressed = states.pressed_at(db, application)
        # Mail from before Submit was pressed proves nothing.
        recruitment._confirm_by_mail(db, application, "applied", pressed.replace(year=2020))
        assert application.status == "submission_unverified"
        recruitment._confirm_by_mail(db, application, "interview", pressed)
        assert application.status == "submission_unverified"
        recruitment._confirm_by_mail(db, application, "applied", pressed)
        db.commit()
    sent = client.get(live_ready).json()
    assert sent["status"] == "submitted"
    assert sent["confirmation_evidence"] == "The employer's confirmation email arrived."


def test_a_confirmed_submission_keeps_its_evidence(client, app, live_ready):
    _submit(client, live_ready)
    run_pending(ctx_for(app), app.state.sessionmaker)
    sent = client.get(live_ready).json()
    assert sent["status"] == "submitted" and sent["stage"] == "submitted"
    assert sent["confirmation_evidence"].startswith("The employer's page said:")
    with app.state.sessionmaker() as db:
        statuses = db.scalars(
            select(ApplicationEvent.status).order_by(ApplicationEvent.created_at)
        ).all()
    assert statuses[-4:] == ["submitting", "filling", "confirming", "submitted"]
