import json
import uuid

import pytest

from app.services.ai.base import ProviderKind, ProviderRateLimitedError
from app.services.clarifications.grounding import Passage, verified_passages
from tests.conftest import register
from tests.discovery_fixtures import FakeBoards
from tests.doc_factory import SAMPLE_RESUME_LINES, make_pdf
from tests.test_ai_api import _fake_router
from tests.test_jobs_api import H, add, fetch

QUESTION = "What did you build for the widget project?"
EVIDENCE = "I built an accessible widget interface and documented deployment."


def prepare(client, app):
    app.state.discovery_transport = FakeBoards().transport()
    register(client, "ada@example.com")
    fetch(client, add(client, "greenhouse")["id"])
    job = client.get("/api/jobs").json()["items"][0]
    return client.post(f"/api/applications/by-job/{job['id']}", headers=H).json()


def ask(client, application, question=QUESTION, **extra):
    response = client.post(
        f"/api/clarifications/by-application/{application['id']}",
        json={"question": question, **extra},
        headers=H,
    )
    assert response.status_code == 200, response.text
    return response.json()


def knowledge(client, name, content):
    response = client.post(
        "/api/knowledge/files",
        json={"path": name, "content": content},
        headers=H,
    )
    assert response.status_code == 201, response.text


def action(client, item, name, body=None):
    return client.post(f"/api/clarifications/{item['id']}/{name}", json=body, headers=H)


def dry_run(client, application):
    return client.post(
        f"/api/applications/{application['id']}/dry-run",
        json={"request_id": str(uuid.uuid4())},
        headers=H,
    ).json()


def test_grounded_answer_and_resume_workflow(client, app, monkeypatch):
    application = prepare(client, app)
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
            files={"file": ("practice.pdf", make_pdf(SAMPLE_RESUME_LINES), "application/pdf")},
            headers=H,
        ).status_code
        == 201
    )
    knowledge(client, "widget.md", f"# Widget project\n{EVIDENCE}")
    knowledge(client, "widget-private.md", "# Widget\nMy password is synthetic-private-passphrase.")
    assert (
        client.post(
            "/api/answers",
            headers=H,
            json={
                "question": QUESTION,
                "company": "Another Company",
                "answer": "Another company story.",
            },
        ).status_code
        == 201
    )

    def select_evidence(request):
        context = json.loads(request.untrusted_context)
        assert request.task == "generate_short_answer"
        assert context["question"] == QUESTION
        assert "password" not in request.untrusted_context
        assert "Another company story" not in request.untrusted_context
        assert "ada@example.com" not in request.untrusted_context
        assert "widget.md" not in request.untrusted_context
        return {
            "passage_ids": [next(p["id"] for p in context["passages"] if p["text"] == EVIDENCE)]
        }

    fake = _fake_router(app, {ProviderKind.LOCAL: [select_evidence]})[ProviderKind.LOCAL]
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)

    item = ask(client, application)
    assert item["status"] == "pending"
    assert ask(client, application, f"  {QUESTION.upper()}  ")["id"] == item["id"]
    assert dry_run(client, application)["status"] == "awaiting_answers"
    assert fake.requests == []

    response = action(client, item, "suggest")
    assert response.status_code == 200, response.text
    suggestion = response.json()
    assert suggestion["suggestion"] == EVIDENCE
    assert suggestion["citations"] == [{"label": "widget.md · Widget project", "quote": EVIDENCE}]
    assert suggestion["status"] == "pending"
    assert len(client.get("/api/answers").json()) == 1

    approved = action(client, item, "approve", {"answer": EVIDENCE}).json()
    assert approved["status"] == "approved"
    assert approved["citations"] == suggestion["citations"]
    assert approved["answer_id"]
    assert action(client, item, "approve", {"answer": EVIDENCE}).json() == approved
    assert action(client, item, "skip").status_code == 409
    library = client.get(f"/api/answers/{approved['answer_id']}").json()
    assert library["answer"] == EVIDENCE
    assert library["company"] == application["company"]
    assert len(library["versions"]) == 1
    assert (
        client.get(f"/api/applications/{application['id']}").json()["status"] == "ready_to_resume"
    )

    # Resuming runs the employer's form again. Approved answers fill the form's matching
    # questions (see test_ats); this one isn't on the form, and the copy's own age
    # question now waits for the user.
    resumed = dry_run(client, application)
    assert resumed["status"] == "awaiting_answers"
    assert resumed["resume_attached"]
    assert [e["status"] for e in resumed["events"]][-2:] == ["ready_to_resume", "awaiting_answers"]


def test_why_company_draft_uses_profile_and_posting_without_notes(client, app):
    application = prepare(client, app)
    question = f"Why {application['company']}?"
    item = ask(client, application, question)
    assert action(client, item, "suggest").json()["reason"] == "insufficient_evidence"

    experience = "Built and shipped an accessible widget interface."
    response = client.put(
        "/api/profile",
        headers=H,
        json={
            "email": "synthetic-private@example.org",
            "experiences": [
                {
                    "title": "Software Intern",
                    "company": "Widget Studio",
                    "description": f"{experience} Contact synthetic-private@example.org.",
                }
            ],
        },
    )
    assert response.status_code == 200, response.text
    assert (
        client.put(
            "/api/automation/instructions",
            headers=H,
            json={"application_instructions": ["Keep answers concise."]},
        ).status_code
        == 204
    )

    draft = "I want to help build and ship products, building on my accessible widget work."

    def compose(request):
        context = json.loads(request.untrusted_context)
        assert context["question"] == question
        assert context["candidate_guidance"] == ["Keep answers concise."]
        assert "synthetic-private@example.org" not in request.untrusted_context
        candidate = next(p for p in context["passages"] if p["text"] == experience)
        employer = next(p for p in context["passages"] if p["source"] == "employer")
        return {"answer": draft, "passage_ids": [candidate["id"], employer["id"]]}

    _fake_router(app, {ProviderKind.LOCAL: [compose]})
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)
    response = action(client, item, "suggest")
    assert response.status_code == 200, response.text
    suggestion = response.json()
    assert suggestion["status"] == "pending"
    assert suggestion["reason"] == "drafted_for_review"
    assert suggestion["suggestion"] == draft
    assert suggestion["citations"][0]["quote"] == experience
    assert suggestion["citations"][1]["label"] == f"Job posting · {application['company']}"


def test_sensitive_and_user_flagged_questions_stay_manual(client, app):
    application = prepare(client, app)
    fake = _fake_router(app, {ProviderKind.LOCAL: []})[ProviderKind.LOCAL]
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)
    sensitive = ask(client, application, "Do you require visa sponsorship?")
    flagged = ask(client, application)
    flagged = ask(client, application, sensitive=True)
    for item in (sensitive, flagged):
        assert item["reason"] == "sensitive"
        assert action(client, item, "suggest").json()["suggestion"] is None
    assert fake.requests == []
    approved = action(client, sensitive, "approve", {"answer": "Yes."}).json()
    assert approved["answer_id"] is None
    assert client.get("/api/answers").json() == []
    assert dry_run(client, application)["status"] == "awaiting_answers"
    assert action(client, flagged, "skip").json()["status"] == "skipped"
    assert client.get("/api/clarifications?pending_only=true").json() == []
    assert (
        client.get(f"/api/applications/{application['id']}").json()["status"] == "ready_to_resume"
    )


def test_missing_evidence_provider_and_rejected_draft(client, app):
    application = prepare(client, app)
    item = ask(client, application)
    assert action(client, item, "suggest").json()["reason"] == "insufficient_evidence"
    knowledge(client, "widget.md", f"# Widget project\n{EVIDENCE}")
    assert action(client, item, "suggest").json()["reason"] == "provider_setup"
    fake = _fake_router(
        app,
        {ProviderKind.LOCAL: [{"passage_ids": [999]}, {"answer": "Invented metric."}]},
    )[ProviderKind.LOCAL]
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)
    rejected = action(client, item, "suggest").json()
    assert rejected["reason"] == "provider_unavailable"
    assert rejected["suggestion"] is None
    assert rejected["citations"] == []
    assert rejected["status"] == "pending"
    assert len(fake.requests) == 2

    _fake_router(app, {ProviderKind.LOCAL: [ProviderRateLimitedError("slow down")]})
    assert action(client, item, "suggest").json()["reason"] == "provider_unavailable"
    approved = action(
        client, item, "approve", {"answer": "My own answer.", "company_specific": False}
    ).json()
    answer = client.get(f"/api/answers/{approved['answer_id']}").json()
    assert answer["company"] is None


@pytest.mark.parametrize("ids", [[True], [-1], [0, 0], [1], "0"])
def test_unverified_passage_ids_are_rejected(ids):
    assert verified_passages({"passage_ids": ids}, [Passage("Notes", EVIDENCE)]) == []


def test_verification_code_question_can_only_be_skipped(client, app):
    application = prepare(client, app)
    item = ask(client, application, "Enter your one-time code.")
    assert item["reason"] == "credential"
    assert action(client, item, "suggest").json()["suggestion"] is None
    response = action(client, item, "approve", {"answer": "000000"})
    assert response.status_code == 409
    assert action(client, item, "skip").json()["approved_answer"] is None
