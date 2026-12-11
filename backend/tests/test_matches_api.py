import httpx
import pytest

from app.services.ai.base import ProviderKind, ProviderRateLimitedError
from tests.conftest import ORIGIN, register
from tests.discovery_fixtures import iso
from tests.test_ai_api import _fake_router
from tests.test_profile import FULL_PROFILE

H = {"Origin": ORIGIN}

POSTINGS = [
    {
        "id": 1,
        "title": "Software Engineer Intern",
        "location": {"name": "New York, NY"},
        "content": "&lt;p&gt;Python and TypeScript. Students graduating in 2028.&lt;/p&gt;",
    },
    {
        "id": 2,
        "title": "Data Engineer Intern",
        "location": {"name": "Boston, MA"},
        "content": "&lt;p&gt;Java, Spark, Kubernetes. We cannot sponsor visas.&lt;/p&gt;",
    },
    {
        "id": 3,
        "title": "Senior Accountant",
        "location": {"name": "Paris"},
        "content": "&lt;p&gt;Excel.&lt;/p&gt;",
    },
]


def handler(request: httpx.Request) -> httpx.Response:
    jobs = [
        {
            **p,
            "company_name": "Example Labs",
            "first_published": iso(1),
            "absolute_url": f"https://job-boards.greenhouse.io/examplelabs/jobs/{p['id']}",
        }
        for p in POSTINGS
    ]
    return httpx.Response(200, json={"jobs": jobs, "meta": {"total": len(jobs)}})


@pytest.fixture
def boards(app):
    app.state.discovery_transport = httpx.MockTransport(handler)


def follow(client) -> None:
    src = client.post(
        "/api/jobs/sources", json={"kind": "greenhouse", "identifier": "examplelabs"}, headers=H
    ).json()
    client.post(f"/api/jobs/sources/{src['id']}/fetch", headers=H)


def setup_user(client, email="ada@example.com", profile=FULL_PROFILE) -> dict[str, str]:
    register(client, email)
    client.put("/api/profile", json=profile, headers=H)
    follow(client)
    res = client.post("/api/matches/refresh", headers=H)
    assert res.status_code == 200, res.text
    return {j["title"]: j["id"] for j in client.get("/api/jobs").json()["items"]}


def test_matches_require_login(client):
    assert client.post("/api/matches/refresh", headers=H).status_code == 401


def test_refresh_scores_jobs_and_is_incremental(client, boards):
    ids = setup_user(client)
    assert client.post("/api/matches/refresh", headers=H).json() == {"updated": 0, "total": 3}

    jobs = client.get("/api/jobs?sort=score").json()["items"]
    assert jobs[0]["title"] == "Software Engineer Intern"
    assert jobs[0]["match"]["eligibility_status"] == "eligible"
    assert jobs[0]["match"]["score"] > jobs[-1]["match"]["score"]

    detail = client.get(f"/api/matches/{ids['Software Engineer Intern']}").json()
    assert detail["rules_detail"]["matched_skills"] == ["Python", "TypeScript"]
    assert detail["eligibility"][0]["check"] == "graduation"

    # Profile changes make results stale; refresh recomputes them.
    client.put("/api/profile", json={**FULL_PROFILE, "requires_sponsorship": True}, headers=H)
    assert client.post("/api/matches/refresh", headers=H).json()["updated"] == 3
    data = client.get(f"/api/matches/{ids['Data Engineer Intern']}").json()
    assert data["eligibility_status"] == "ineligible"


def test_unanswered_sponsorship_needs_review(client, boards):
    profile = {**FULL_PROFILE, "requires_sponsorship": None}
    ids = setup_user(client, profile=profile)
    data = client.get(f"/api/matches/{ids['Data Engineer Intern']}").json()
    assert data["eligibility_status"] == "needs_review"


def test_recommended_filter_uses_threshold_and_eligibility(client, boards):
    setup_user(client)
    client.put("/api/jobs/preferences", json={"min_score": 70, "keywords": ["engineer"]}, headers=H)
    client.post("/api/matches/refresh", headers=H)
    titles = [j["title"] for j in client.get("/api/jobs?recommended=true").json()["items"]]
    assert titles == ["Software Engineer Intern"]
    client.put("/api/jobs/preferences", json={"min_score": 0}, headers=H)
    client.post("/api/matches/refresh", headers=H)
    assert client.get("/api/jobs?recommended=true").json()["total"] == 3


def test_save_and_dismiss(client, boards):
    ids = setup_user(client)
    sid, did = ids["Software Engineer Intern"], ids["Senior Accountant"]
    assert (
        client.put(f"/api/matches/{sid}/state", json={"state": "saved"}, headers=H).json()["state"]
        == "saved"
    )
    client.put(f"/api/matches/{did}/state", json={"state": "dismissed"}, headers=H)
    assert client.get("/api/jobs").json()["total"] == 2
    assert client.get("/api/jobs?include_dismissed=true").json()["total"] == 3
    assert [j["id"] for j in client.get("/api/jobs?saved_only=true").json()["items"]] == [sid]
    bad = client.put(f"/api/matches/{sid}/state", json={"state": "applied"}, headers=H)
    assert bad.status_code == 422


def test_ai_score_blends_grounds_and_goes_stale(client, app, boards):
    ids = setup_user(client)
    jid = ids["Software Engineer Intern"]
    fakes = _fake_router(
        app,
        {
            ProviderKind.LOCAL: [
                {
                    "score": 90,
                    "summary": "You match well.",
                    "recommendation": "strong_match",
                    "gaps": ["No internship at scale"],
                    "strengths": [
                        {"point": "Python and TypeScript", "evidence": ["S1"]},
                        {"point": "Invented claim", "evidence": ["Z9"]},
                    ],
                }
            ]
        },
    )
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)

    before = client.get(f"/api/matches/{jid}").json()["rules_score"]
    res = client.post(f"/api/matches/{jid}/ai-score", headers=H)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ai_score"] == 90 and body["score"] == round(0.7 * 90 + 0.3 * before)
    assert [s["point"] for s in body["ai_explanation"]["strengths"]] == ["Python and TypeScript"]
    assert body["ai_explanation"]["dropped_unsupported"] == 1
    assert body["ai_provider"] == "local" and body["ai_stale"] is False

    sent = fakes[ProviderKind.LOCAL].requests[0]
    assert sent.task == "evaluate_job_match" and "Python and TypeScript" in sent.untrusted_context
    assert "ada@example.com" not in sent.instructions and "Ada Testperson" not in sent.instructions

    client.put("/api/profile", json={**FULL_PROFILE, "skills": ["Python"]}, headers=H)
    client.post("/api/matches/refresh", headers=H)
    stale = client.get(f"/api/matches/{jid}").json()
    assert stale["ai_stale"] is True and stale["ai_score"] == 90


def test_ai_score_without_provider_or_when_all_fail(client, app, boards):
    ids = setup_user(client)
    jid = ids["Software Engineer Intern"]
    assert client.post(f"/api/matches/{jid}/ai-score", headers=H).status_code == 409

    _fake_router(app, {ProviderKind.LOCAL: [ProviderRateLimitedError("slow down")] * 2})
    client.put("/api/ai/providers/local", json={"enabled": True, "model": "m"}, headers=H)
    res = client.post(f"/api/matches/{jid}/ai-score", headers=H)
    assert res.status_code == 503
    assert res.json()["detail"]["attempts"][0]["outcome"] == "rate_limited"
    assert client.get(f"/api/matches/{jid}").json()["ai_score"] is None
