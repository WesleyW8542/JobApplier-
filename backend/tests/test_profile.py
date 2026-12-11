from tests.conftest import register

FULL_PROFILE = {
    "full_name": "Ada Testperson",
    "email": "ada@example.com",
    "phone": "555-0100",
    "location": "Springfield",
    "github_url": "https://github.com/example-ada",
    "work_authorization": "citizen_or_permanent_resident",
    "requires_sponsorship": False,
    "skills": ["Python", "TypeScript"],
    "employment_types": ["internship"],
    "education": [
        {"school": "Example State University", "degree": "B.S.", "field_of_study": "Computer Science",
         "end_date": "2028-05", "gpa": "3.8/4.0"}
    ],
    "experiences": [
        {"company": "Example Corp", "title": "Software Intern", "start_date": "2026-06",
         "end_date": "2026-08", "description": "Built an internal dashboard."}
    ],
    "projects": [
        {"name": "Job tracker", "technologies": ["FastAPI", "Next.js"],
         "url": "https://example.com/tracker"}
    ],
}


def test_profile_requires_login(client):
    assert client.get("/api/profile").status_code == 401
    assert client.put("/api/profile", json={}).status_code == 401


def test_new_user_gets_empty_profile_with_sensitive_fields_unanswered(client):
    register(client, "ada@example.com")
    body = client.get("/api/profile").json()
    assert body["full_name"] is None
    # Never defaulted or inferred.
    assert body["work_authorization"] is None
    assert body["requires_sponsorship"] is None
    assert body["education"] == []


def test_profile_round_trip(client):
    register(client, "ada@example.com")
    res = client.put("/api/profile", json=FULL_PROFILE)
    assert res.status_code == 200, res.text
    body = client.get("/api/profile").json()
    assert body["full_name"] == "Ada Testperson"
    assert body["requires_sponsorship"] is False
    assert body["education"][0]["end_date"] == "2028-05"
    assert body["projects"][0]["technologies"] == ["FastAPI", "Next.js"]


def test_put_replaces_lists_and_preserves_order(client):
    register(client, "ada@example.com")
    client.put("/api/profile", json=FULL_PROFILE)
    updated = {**FULL_PROFILE, "experiences": [
        {"company": "B Co", "title": "Intern"}, {"company": "A Co", "title": "Intern"},
    ]}
    body = client.put("/api/profile", json=updated).json()
    assert [e["company"] for e in body["experiences"]] == ["B Co", "A Co"]


def test_blank_strings_are_stored_as_unanswered(client):
    register(client, "ada@example.com")
    body = client.put("/api/profile", json={"full_name": "  ", "phone": "", "work_authorization": ""}).json()
    assert body["full_name"] is None
    assert body["phone"] is None
    assert body["work_authorization"] is None


def test_invalid_input_rejected(client):
    register(client, "ada@example.com")
    assert client.put("/api/profile", json={"github_url": "javascript:alert(1)"}).status_code == 422
    assert client.put("/api/profile", json={"education": [{"school": "X", "end_date": "May 2028"}]}).status_code == 422
    assert client.put("/api/profile", json={"work_authorization": "probably"}).status_code == 422
    assert client.put("/api/profile", json={"skills": ["x"] * 101}).status_code == 422
