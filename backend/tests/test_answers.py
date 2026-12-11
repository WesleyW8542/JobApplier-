"""Answer library: CRUD, versioning and company-scoped suggestions."""

from tests.conftest import register

WHY_US = {
    "question": "Why do you want to work at Example Corp?",
    "category": "motivation",
    "company": "Example Corp",
    "answer": "Example Corp's developer tools are ones I already use daily.",
}
GENERAL = {
    "question": "Why do you want to work here?",
    "category": "motivation",
    "answer": "I want to build reliable backend systems with a strong team.",
}


def test_requires_login(client):
    assert client.get("/api/answers").status_code == 401
    assert client.get("/api/answers/suggest", params={"question": "x"}).status_code == 401


def test_create_update_and_versions(client):
    register(client, "ada@example.com")
    res = client.post("/api/answers", json=GENERAL)
    assert res.status_code == 201, res.text
    answer = res.json()
    assert answer["version"] == 1 and len(answer["versions"]) == 1
    aid = answer["id"]

    # Same text: no new version. New text: version 2, history kept.
    assert client.patch(f"/api/answers/{aid}", json={"answer": GENERAL["answer"]}).json()["version"] == 1
    updated = client.patch(f"/api/answers/{aid}", json={"answer": "Version two."}).json()
    assert updated["version"] == 2
    assert [v["version"] for v in updated["versions"]] == [2, 1]

    restored = client.post(f"/api/answers/{aid}/versions/1/restore").json()
    assert restored["version"] == 3 and restored["answer"] == GENERAL["answer"]
    assert client.post(f"/api/answers/{aid}/versions/99/restore").status_code == 404

    assert client.delete(f"/api/answers/{aid}").status_code == 204
    assert client.get(f"/api/answers/{aid}").status_code == 404


def test_validation(client):
    register(client, "ada@example.com")
    assert client.post("/api/answers", json={**GENERAL, "answer": "   "}).status_code == 422
    assert client.post("/api/answers", json={**GENERAL, "category": "nope"}).status_code == 422
    blank_company = client.post("/api/answers", json={**GENERAL, "company": "  "}).json()
    assert blank_company["company"] is None


def test_company_answers_never_leak_to_other_companies(client):
    register(client, "ada@example.com")
    client.post("/api/answers", json=WHY_US)
    client.post("/api/answers", json=GENERAL)

    def suggest(company=None):
        params = {"question": "Why do you want to work for us?"}
        if company:
            params["company"] = company
        return [a["question"] for a in client.get("/api/answers/suggest", params=params).json()]

    # Company match is case-insensitive.
    assert set(suggest("example corp")) == {WHY_US["question"], GENERAL["question"]}
    assert suggest("Other Inc") == [GENERAL["question"]]
    assert suggest() == [GENERAL["question"]]


def test_clearing_company_is_explicit(client):
    register(client, "ada@example.com")
    aid = client.post("/api/answers", json=WHY_US).json()["id"]
    # Omitting company keeps it; only clear_company widens reuse.
    assert client.patch(f"/api/answers/{aid}", json={"category": "other"}).json()["company"] == "Example Corp"
    assert client.patch(f"/api/answers/{aid}", json={"clear_company": True}).json()["company"] is None


def test_suggest_with_no_usable_terms(client):
    register(client, "ada@example.com")
    client.post("/api/answers", json=GENERAL)
    assert client.get("/api/answers/suggest", params={"question": "?!"}).json() == []
