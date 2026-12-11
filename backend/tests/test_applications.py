import uuid

import pytest

from app.services.applications import browser
from tests.conftest import register
from tests.discovery_fixtures import FakeBoards
from tests.doc_factory import SAMPLE_RESUME_LINES, make_pdf
from tests.test_jobs_api import H, add, fetch


def test_draft_and_browser_preview(client, app):
    app.state.discovery_transport = FakeBoards().transport()
    register(client, "ada@example.com")
    fetch(client, add(client, "greenhouse")["id"])
    job_id = client.get("/api/jobs").json()["items"][0]["id"]

    draft = client.post(f"/api/applications/by-job/{job_id}", headers=H).json()
    assert draft["status"] == "draft"
    assert len(draft["events"]) == 1
    assert client.post(f"/api/applications/by-job/{job_id}", headers=H).json() == draft

    path = f"/api/applications/{draft['id']}"
    assert client.get(f"{path}/screenshot").status_code == 404
    request_id = str(uuid.uuid4())
    response = client.post(f"{path}/dry-run", headers=H, json={"request_id": request_id})
    assert response.status_code == 200, response.text
    incomplete = response.json()
    assert incomplete["status"] == "needs_review"
    assert incomplete["missing_fields"] == ["Full name", "Email", "Résumé"]
    assert incomplete["resume_attached"] is False

    assert (
        client.put(
            "/api/profile",
            json={"full_name": "Ada Testperson", "email": "ada@example.com"},
            headers=H,
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/documents",
            data={"kind": "resume"},
            files={
                "file": ("practice-resume.pdf", make_pdf(SAMPLE_RESUME_LINES), "application/pdf")
            },
            headers=H,
        ).status_code
        == 201
    )
    # Replaying a request does not rerun the browser or add an event.
    assert (
        client.post(f"{path}/dry-run", headers=H, json={"request_id": request_id}).json()
        == incomplete
    )

    result = client.post(
        f"{path}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())}
    ).json()
    assert result["status"] == "preview_ready"
    assert result["missing_fields"] == []
    assert result["resume_attached"] is True
    assert [event["status"] for event in result["events"]] == [
        "draft",
        "needs_review",
        "preview_ready",
    ]
    assert client.get("/api/applications").json()[0]["id"] == draft["id"]
    assert client.get(path).json() == result
    screenshot = client.get(f"{path}/screenshot")
    assert screenshot.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert screenshot.headers["cache-control"] == "private, no-store"

    # Request bodies cannot override the trusted preview destination.
    rejected = client.post(
        f"{path}/dry-run",
        headers=H,
        json={"request_id": str(uuid.uuid4()), "url": "http://127.0.0.1/private"},
    )
    assert rejected.status_code == 422


def test_failed_run_keeps_an_event_and_can_be_retried(client, app, monkeypatch):
    app.state.discovery_transport = FakeBoards().transport()
    register(client, "ada@example.com")
    fetch(client, add(client, "lever")["id"])
    job_id = client.get("/api/jobs").json()["items"][0]["id"]
    application_id = client.post(f"/api/applications/by-job/{job_id}", headers=H).json()["id"]
    path = f"/api/applications/{application_id}"

    def fail(*args, **kwargs):
        raise browser.PreviewError("Synthetic browser error")

    with monkeypatch.context() as patch:
        patch.setattr(browser, "run_preview", fail)
        result = client.post(f"{path}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())})
        assert result.json()["status"] == "preview_failed"
        assert result.json()["events"][-1]["status"] == "preview_failed"
        assert client.get(f"{path}/screenshot").status_code == 404
    result = client.post(f"{path}/dry-run", headers=H, json={"request_id": str(uuid.uuid4())})
    assert result.json()["status"] == "needs_review"


@pytest.mark.parametrize("layout", ["greenhouse", "lever", "ashby"])
def test_browser_fills_practice_ats_and_stops_at_review(layout):
    # Fixtures are fulfilled inside Chromium. Each review is visible only once the
    # mock site observes the exact text, selected file and all expected steps.
    contact = {
        "greenhouse": '<label>Full name<input name="full_name" required></label>',
        "lever": '<label>Name<input name="name" type="text" required></label>',
        "ashby": '<label>Name<textarea name="name" required></textarea></label>',
    }[layout]
    html = (
        f"""<!doctype html>
    <form method="post" action="/submit">
      <section data-step="contact">
        {contact}
        <button type="button" data-next>Next</button>
      </section>
      <section data-step="upload" hidden>
        <input type="email" name="email" required>
        <input type="file" name="resume" required>
        <button type="button" data-next>Next</button>
      </section>
      <section data-step="review" hidden>
        <button type="submit">Submit</button>
      </section>
    </form>
    """
        + """
    <script>
      const [contact, upload, review] = document.querySelectorAll('[data-step]');
      contact.querySelector('button').onclick = () => {
        if (contact.querySelector('[required]').value !== 'Ada Testperson') return;
        contact.hidden = true;
        upload.hidden = false;
      };
      upload.querySelector('button').onclick = async () => {
        const file = upload.querySelector('[name=resume]').files[0];
        const value = upload.querySelector('[name=email]').value;
        if (value !== 'ada@example.com' || file?.name !== 'practice.pdf') return;
        if (file.type !== 'application/pdf' || await file.text() !== 'practice PDF') return;
        upload.hidden = true;
        review.hidden = false;
      };
      document.querySelector('form').onsubmit = () => { review.hidden = true; };
    </script>
    """
    )
    result = browser.run_preview(
        {"full_name": "Ada Testperson", "email": "ada@example.com"},
        {"name": "practice.pdf", "mimeType": "application/pdf", "buffer": b"practice PDF"},
        html=html,
    )
    assert result.resume_attached
    assert result.missing_fields == []
    assert result.screenshot.startswith(b"\x89PNG")


def test_submit_button_is_never_used_as_a_next_action():
    html = """<form method="post" action="/submit">
      <section data-step="contact">
        <input name="name">
        <button type="submit" data-next>Continue</button>
      </section>
      <section data-step="review" hidden>Review</section>
    </form>
    <script>
      document.querySelector('form').onsubmit = (event) => {
        event.preventDefault();
        document.querySelector('[data-step=review]').hidden = false;
      };
    </script>
    """
    with pytest.raises(browser.PreviewError, match="did not reach"):
        browser.run_preview({"full_name": "Ada Testperson"}, None, html=html)
