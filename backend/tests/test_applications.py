import uuid

from app.services.applications.ats import engine
from tests.conftest import register
from tests.discovery_fixtures import FakeBoards
from tests.test_jobs_api import H, add, fetch


def _draft(client, app, board="greenhouse"):
    app.state.discovery_transport = FakeBoards().transport()
    register(client, "ada@example.com")
    fetch(client, add(client, board)["id"])
    job_id = client.get("/api/jobs").json()["items"][0]["id"]
    return client.post(f"/api/applications/by-job/{job_id}", headers=H).json(), job_id


def test_draft_and_preview_on_the_practice_copy(client, app):
    draft, job_id = _draft(client, app)
    assert draft["status"] == "draft" and len(draft["events"]) == 1
    assert client.post(f"/api/applications/by-job/{job_id}", headers=H).json() == draft

    path = f"/api/applications/{draft['id']}"
    assert client.get(f"{path}/screenshot").status_code == 404
    request_id = str(uuid.uuid4())
    response = client.post(f"{path}/dry-run", headers=H, json={"request_id": request_id})
    assert response.status_code == 200, response.text
    empty = response.json()
    # An empty profile: profile fields to fill, and one question only the user can answer.
    assert empty["status"] == "awaiting_answers" and empty["ats_kind"] == "greenhouse"
    assert {"First Name", "Email", "Resume/CV"} <= set(empty["missing_fields"])
    assert not empty["resume_attached"]
    items = client.get(f"/api/clarifications?application_id={draft['id']}").json()
    assert [i["question"].split("\n")[0] for i in items] == ["Are you at least 18 years old?"]

    # Replaying a request does not rerun the browser or add an event.
    again = client.post(f"{path}/dry-run", headers=H, json={"request_id": request_id})
    assert again.json() == empty
    assert client.get("/api/applications").json()[0]["id"] == draft["id"]
    screenshot = client.get(f"{path}/screenshot")
    assert screenshot.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert screenshot.headers["cache-control"] == "private, no-store"

    # Request bodies cannot steer the browser anywhere.
    rejected = client.post(
        f"{path}/dry-run",
        headers=H,
        json={"request_id": str(uuid.uuid4()), "url": "http://127.0.0.1/private"},
    )
    assert rejected.status_code == 422


def test_failures_and_handovers_keep_an_event_and_can_be_retried(client, app, monkeypatch):
    draft, _ = _draft(client, app, "lever")
    path = f"/api/applications/{draft['id']}"

    def fail(*args, **kwargs):
        raise engine.EngineError("The application page didn't respond in time.")

    def captcha(*args, **kwargs):
        raise engine.NeedsHuman("captcha", "The site asked for a CAPTCHA.", b"\x89PNG shot")

    with monkeypatch.context() as patch:
        patch.setattr(engine, "run", fail)
        result = client.post(f"{path}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())})
        assert result.json()["status"] == "preview_failed"
        assert "didn't respond" in result.json()["status_detail"]
        assert client.get(f"{path}/screenshot").status_code == 404

        patch.setattr(engine, "run", captcha)
        result = client.post(f"{path}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())})
        body = result.json()
        assert body["status"] == "needs_action" and body["action_reason"] == "captcha"
        assert [e["status"] for e in body["events"]][-2:] == ["preview_failed", "needs_action"]

    result = client.post(f"{path}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())})
    assert result.json()["status"] == "needs_review"  # the real copy runs again


def test_not_for_me_removes_the_draft_and_dismisses_the_job(client, app):
    from sqlalchemy import select

    from app.models.application import Application
    from app.models.automation import TaskRun
    from app.models.matching import JobMatch
    from app.services.automation import queue

    draft, job_id = _draft(client, app)
    path = f"/api/applications/{draft['id']}"
    with app.state.sessionmaker() as db:
        user_id = db.get(Application, uuid.UUID(draft["id"])).user_id
        queue.enqueue(
            db,
            user_id,
            "submit_application",
            f"submit:{draft['id']}",
            payload={"application_id": draft["id"]},
        )
        db.commit()

    assert client.delete(path, headers=H).status_code == 204
    assert client.get(path).status_code == 404
    assert client.get("/api/applications").json() == []
    with app.state.sessionmaker() as db:
        match = db.scalar(select(JobMatch).where(JobMatch.job_id == uuid.UUID(job_id)))
        assert match.state == "dismissed"
        task = db.scalar(select(TaskRun).where(TaskRun.kind == "submit_application"))
        assert task.state == "cancelled"
    # A dismissed job leaves the default job list, and the draft is gone for good.
    assert all(item["id"] != job_id for item in client.get("/api/jobs").json()["items"])
    assert client.delete(path, headers=H).status_code == 404
