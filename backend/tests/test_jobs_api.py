from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from app.models.jobs import Job, JobSource
from app.services.discovery.sources.radar import RAW as RADAR_FEED
from tests.conftest import ORIGIN, make_client, register
from tests.discovery_fixtures import FakeBoards, iso

H = {"Origin": ORIGIN}


@pytest.fixture
def boards(app) -> FakeBoards:
    fake = FakeBoards()
    app.state.discovery_transport = fake.transport()
    return fake


def add(client, kind: str, identifier: str = "examplelabs") -> dict:
    res = client.post("/api/jobs/sources", json={"kind": kind, "identifier": identifier}, headers=H)
    assert res.status_code == 201, res.text
    return res.json()


def fetch(client, source_id: str) -> dict:
    res = client.post(f"/api/jobs/sources/{source_id}/fetch", headers=H)
    assert res.status_code == 200, res.text
    return res.json()


def expire_cooldown(app) -> None:
    with app.state.sessionmaker() as db:
        db.execute(
            update(JobSource).values(last_fetched_at=JobSource.last_fetched_at - timedelta(hours=1))
        )
        db.commit()


def test_internship_track_combines_tracker_and_direct_board(client, app, boards):
    direct = boards.transport()
    radar = {
        "identity": "synthetic:intern-1",
        "company": "Example Robotics",
        "title": "Platform Intern",
        "category": "software",
        "url": "https://careers.example.org/intern-1",
        "is_first_party": True,
        "level": "intern",
        "status": "open",
        "posted": {"value": iso(0.5)},
    }

    def respond(request):
        if str(request.url) != RADAR_FEED:
            return direct.handle_request(request)
        return httpx.Response(
            200,
            json={
                "listings": [
                    radar,
                    dict(
                        radar, identity="community", is_first_party=False, title="Community Intern"
                    ),
                    dict(radar, identity="closed", status="closed", title="Closed Intern"),
                    dict(radar, identity="grad", level="new_grad", title="Graduate Engineer"),
                    dict(radar, identity="invalid", url="https://user@careers.example.org/intern"),
                ]
            },
        )

    app.state.discovery_transport = httpx.MockTransport(respond)
    register(client, "alice@example.com")
    assert (
        fetch(client, add(client, "radar", "https://github.com/IS-tib/internship-radar")["id"])[
            "new_jobs"
        ]
        == 1
    )
    fetch(client, add(client, "greenhouse")["id"])

    response = client.get("/api/jobs?internship_track=software&first_seen_days=1")
    assert response.status_code == 200
    jobs = {job["title"]: job for job in response.json()["items"]}
    assert set(jobs) == {
        "Platform Intern",
        "Software Engineer Intern",
        "Software Engineer Intern 2",
    }
    assert jobs["Platform Intern"]["posted_date_confidence"] == "inferred"
    assert client.get("/api/jobs?internship_track=data&first_seen_days=1").json()["total"] == 0
    verified = client.get("/api/jobs?internship_track=software&verified_only=true").json()
    assert verified["total"] == 2

    with make_client(app) as bob:
        register(bob, "bob@example.com")
        assert bob.get("/api/jobs?internship_track=software&first_seen_days=1").json()["total"] == 0
        assert bob.get("/api/jobs/sources").json() == []


def test_jobs_require_login(client):
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/api/jobs/sources").status_code == 401


def test_add_fetch_list_and_detail(client, boards):
    register(client, "alice@example.com")
    source = add(client, "greenhouse", "https://job-boards.greenhouse.io/ExampleLabs")
    assert source["identifier"] == "examplelabs"

    result = fetch(client, source["id"])
    assert result["fetched"] is True and result["new_jobs"] == 2
    assert result["source"]["label"] == "Example Labs"
    assert result["source"]["job_count"] == 2 and result["source"]["last_status"] == "ok"

    page = client.get("/api/jobs").json()
    assert page["total"] == 2
    job = page["items"][0]
    assert job["posted_date_confidence"] == "verified" and job["status"] == "open"
    assert "description" not in job

    detail = client.get(f"/api/jobs/{job['id']}").json()
    assert "Build & ship things." in detail["description"]
    assert detail["sources"][0]["source"] == "greenhouse"


def test_duplicate_and_invalid_sources_are_rejected(client, boards):
    register(client, "alice@example.com")
    add(client, "lever")
    dup = client.post(
        "/api/jobs/sources", json={"kind": "lever", "identifier": "ExampleLabs"}, headers=H
    )
    assert dup.status_code == 422 and "already" in dup.json()["detail"]
    bad = client.post(
        "/api/jobs/sources",
        json={"kind": "lever", "identifier": "https://evil.example.com/x"},
        headers=H,
    )
    assert bad.status_code == 422


def test_missing_board_records_error(client, boards):
    register(client, "alice@example.com")
    source = add(client, "ashby", "nosuchboard")
    result = fetch(client, source["id"])
    assert result["source"]["last_status"] == "error"
    assert "not found" in result["source"]["last_error"]


def test_same_posting_from_two_sources_is_one_job(client, boards):
    register(client, "alice@example.com")
    fetch(client, add(client, "greenhouse")["id"])
    fetch(client, add(client, "lever")["id"])
    titles = [j["title"] for j in client.get("/api/jobs").json()["items"]]
    # Greenhouse "Software Engineer Intern" == Lever "Software Engineer Intern (Summer 2027)".
    assert titles.count("Software Engineer Intern") == 1
    assert len(titles) == 3  # GH intern + GH intern 2 + Lever analyst
    job = next(
        j
        for j in client.get("/api/jobs").json()["items"]
        if j["title"] == "Software Engineer Intern"
    )
    sources = {s["source"] for s in client.get(f"/api/jobs/{job['id']}").json()["sources"]}
    assert sources == {"greenhouse", "lever"}


def test_jobs_close_when_delisted_and_reopen(client, app, boards):
    register(client, "alice@example.com")
    source = add(client, "greenhouse")
    fetch(client, source["id"])

    boards.greenhouse_ids = [1]
    expire_cooldown(app)
    result = fetch(client, source["id"])
    assert result["closed_jobs"] == 1 and result["source"]["job_count"] == 1
    assert client.get("/api/jobs").json()["total"] == 1
    closed = client.get("/api/jobs?include_closed=true").json()
    assert closed["total"] == 2
    assert any(j["status"] == "closed" for j in closed["items"])

    boards.greenhouse_ids = [1, 2]
    expire_cooldown(app)
    result = fetch(client, source["id"])
    assert result["new_jobs"] == 0 and result["closed_jobs"] == 0
    assert client.get("/api/jobs").json()["total"] == 2


def test_cooldown_reuses_recent_fetch_across_users(app, boards):
    from tests.conftest import make_client

    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    fetch(alice, add(alice, "greenhouse")["id"])
    calls = len(boards.calls)

    again = fetch(alice, alice.get("/api/jobs/sources").json()[0]["id"])
    assert again["fetched"] is False
    bob_result = fetch(bob, add(bob, "greenhouse")["id"])
    assert bob_result["fetched"] is False and bob_result["source"]["job_count"] == 2
    assert len(boards.calls) == calls  # no new requests to the job board
    assert bob.get("/api/jobs").json()["total"] == 2


def test_fetch_all_skips_disabled_sources(client, boards):
    register(client, "alice@example.com")
    gh = add(client, "greenhouse")
    add(client, "ashby")
    client.patch(f"/api/jobs/sources/{gh['id']}", json={"enabled": False}, headers=H)
    results = client.post("/api/jobs/fetch", headers=H).json()
    assert [r["source"]["kind"] for r in results] == ["ashby"]
    assert client.get("/api/jobs").json()["total"] == 1


def test_disabling_or_removing_a_source_hides_its_jobs(client, app, boards):
    register(client, "alice@example.com")
    source = add(client, "greenhouse")
    fetch(client, source["id"])
    client.patch(f"/api/jobs/sources/{source['id']}", json={"enabled": False}, headers=H)
    assert client.get("/api/jobs").json()["total"] == 0
    client.patch(f"/api/jobs/sources/{source['id']}", json={"enabled": True}, headers=H)
    assert client.get("/api/jobs").json()["total"] == 2
    assert client.delete(f"/api/jobs/sources/{source['id']}", headers=H).status_code == 204
    assert client.get("/api/jobs").json()["total"] == 0
    with app.state.sessionmaker() as db:  # shared public data stays for other followers
        assert db.scalar(select(func.count()).select_from(Job)) == 2


def test_filters(client, boards):
    register(client, "alice@example.com")
    for kind in ("greenhouse", "lever", "ashby"):
        fetch(client, add(client, kind)["id"])
    fetch(client, add(client, "simplify", "Summer2027-Internships")["id"])

    def total(query: str) -> int:
        return client.get(f"/api/jobs?{query}").json()["total"]

    everything = total("")
    assert everything == 5  # dedup: Simplify s-1 == Greenhouse 1 == Lever intern
    assert total("remote=true") == 3  # Lever analyst, Ashby backend, Simplify data intern
    assert total("employment_type=full_time") == 2
    assert total("days=7") == 4  # the Lever analyst was posted 40 days ago
    assert total("q=backend") == 1
    assert total("q=%25") == 0  # wildcards are escaped
    assert total("limit=2") == everything
    assert len(client.get("/api/jobs?limit=2&offset=1").json()["items"]) == 2


def test_preferences_round_trip_and_matching(client, boards):
    register(client, "alice@example.com")
    assert client.get("/api/jobs/preferences").json()["max_age_days"] == 30
    for kind in ("greenhouse", "lever", "ashby"):
        fetch(client, add(client, kind)["id"])

    prefs = {
        "keywords": ["engineer"],
        "exclude_keywords": ["backend"],
        "locations": ["New York"],
        "remote_ok": True,
        "employment_types": ["internship"],
        "max_age_days": 14,
    }
    res = client.put("/api/jobs/preferences", json=prefs, headers=H)
    assert res.status_code == 200 and res.json()["keywords"] == ["engineer"]

    titles = {j["title"] for j in client.get("/api/jobs?matches_preferences=true").json()["items"]}
    assert titles == {"Software Engineer Intern", "Software Engineer Intern 2"}

    bad = client.put("/api/jobs/preferences", json={**prefs, "max_age_days": 0}, headers=H)
    assert bad.status_code == 422


def test_jobright_list_can_be_followed(client, boards):
    register(client, "alice@example.com")
    source = add(
        client, "jobright", "https://github.com/jobright-ai/2026-Software-Engineer-Internship"
    )
    assert source["identifier"] == "2026-Software-Engineer-Internship"
    fetch(client, source["id"])
    jobs = client.get("/api/jobs?employment_type=internship").json()
    assert jobs["total"] == 3
    assert client.get("/api/jobs?remote=true").json()["total"] == 1
    assert {j["company"] for j in jobs["items"]} == {"Example Labs", "Sample Co"}


def test_state_locations_match_by_name_or_code(client, boards):
    register(client, "alice@example.com")
    fetch(client, add(client, "jobright", "2026-Software-Engineer-Internship")["id"])

    def matching(locations: list[str], remote_ok: bool) -> set[str]:
        prefs = {"locations": locations, "remote_ok": remote_ok, "max_age_days": 30}
        assert client.put("/api/jobs/preferences", json=prefs, headers=H).status_code == 200
        items = client.get("/api/jobs?matches_preferences=true").json()["items"]
        return {j["location"] for j in items}

    # The "California + New York" quick pick: "New York, NY, United States" matches by name.
    assert matching(["California", "New York"], False) == {"New York, NY, United States"}
    assert matching(["Texas"], False) == {"Austin, TX"}  # by code
    assert matching(["TX"], True) == {"Austin, TX", "Remote, United States"}


def test_live_discovery_only_checks_enabled_owner_boards_when_due(client, app, boards):
    from tests.conftest import make_client

    assert client.post("/api/jobs/live", headers=H).status_code == 401
    register(client, "alice@example.com")
    bob = make_client(app)
    register(bob, "bob@example.com")
    greenhouse = add(client, "greenhouse")
    hidden = add(client, "lever")
    client.patch(f"/api/jobs/sources/{hidden['id']}", json={"enabled": False}, headers=H)
    bob_source = add(bob, "ashby")

    results = client.post("/api/jobs/live", headers=H).json()
    assert [row["source"]["id"] for row in results] == [greenhouse["id"]]
    assert len(boards.calls) == 1
    assert client.post("/api/jobs/live", headers=H).json() == []
    assert [row["source"]["id"] for row in bob.post("/api/jobs/live", headers=H).json()] == [
        bob_source["id"]
    ]
    expire_cooldown(app)
    client.post("/api/automation/pause", headers=H)
    assert client.post("/api/jobs/live", headers=H).json() == []
    assert len(boards.calls) == 2
    client.post("/api/automation/resume", headers=H)
    boards.greenhouse_ids = [1, 2, 3]
    assert client.post("/api/jobs/live", headers=H).json()[0]["new_jobs"] == 1
    with app.state.sessionmaker() as db:
        now = datetime.now(UTC)
        jobs = {job.title: job for job in db.scalars(select(Job))}
        jobs["Software Engineer Intern"].posted_at = now + timedelta(minutes=5)
        jobs["Software Engineer Intern 3"].posted_at = now - timedelta(hours=2)
        db.commit()
    newest = client.get("/api/jobs?days=1&verified_only=true&sort=recent").json()
    assert [job["title"] for job in newest["items"]] == ["Software Engineer Intern 3"]


def test_live_discovery_shares_rate_limit_cooldown_across_users(client, app):
    import httpx

    from tests.conftest import make_client

    calls = []

    def rate_limited(request):
        calls.append(request.url)
        return httpx.Response(429)

    app.state.discovery_transport = httpx.MockTransport(rate_limited)
    register(client, "alice@example.com")
    bob = make_client(app)
    register(bob, "bob@example.com")
    add(client, "greenhouse")
    add(bob, "greenhouse")

    failed = client.post("/api/jobs/live", headers=H).json()[0]
    shared = bob.post("/api/jobs/live", headers=H).json()[0]
    assert failed["source"]["last_status"] == shared["source"]["last_status"] == "error"
    assert shared["fetched"] is False
    assert "rate limiting" in shared["message"]
    assert len(calls) == 1
    assert bob.post("/api/jobs/live", headers=H).json() == []
