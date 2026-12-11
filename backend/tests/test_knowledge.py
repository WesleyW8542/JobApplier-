"""Knowledge base API: file CRUD, vault import, templates and retrieval."""

import io
import zipfile

from sqlalchemy import func, select

from app.models.knowledge import KnowledgeChunk
from app.services.knowledge import service as knowledge_service
from tests.conftest import register

EXPERIENCE = """# Experience
## Example Corp — Backend Intern
Built a FastAPI service backed by PostgreSQL that cut report time by 40%.
## Sample Labs — Research Assistant
Cleaned survey data with pandas and wrote weekly summaries.
"""

STORIES = """# Stories
## A technical challenge
Our nightly import kept timing out. I profiled it, batched the inserts and the job
dropped from 50 minutes to 6.
"""


def _zip(entries: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _chunk_count(app) -> int:
    with app.state.sessionmaker() as db:
        return db.scalar(select(func.count()).select_from(KnowledgeChunk))


def test_requires_login(client):
    assert client.get("/api/knowledge/files").status_code == 401
    assert client.get("/api/knowledge/search", params={"q": "x"}).status_code == 401
    assert client.post("/api/knowledge/templates").status_code == 401


def test_file_crud_and_reindex(client, app):
    register(client, "ada@example.com")
    res = client.post("/api/knowledge/files", json={"path": "Experience", "content": EXPERIENCE})
    assert res.status_code == 201, res.text
    file = res.json()
    assert file["path"] == "Experience.md"
    assert _chunk_count(app) == 2

    listed = client.get("/api/knowledge/files").json()
    assert [f["path"] for f in listed] == ["Experience.md"]
    assert "content" not in listed[0]  # the list stays light

    res = client.patch(f"/api/knowledge/files/{file['id']}",
                       json={"path": "career/Experience.md", "content": "# One\nbody"})
    assert res.status_code == 200
    assert res.json()["path"] == "career/Experience.md"
    assert _chunk_count(app) == 1  # old chunks replaced, not appended

    assert client.delete(f"/api/knowledge/files/{file['id']}").status_code == 204
    assert client.get(f"/api/knowledge/files/{file['id']}").status_code == 404
    assert _chunk_count(app) == 0


def test_path_rules_and_conflicts(client):
    register(client, "ada@example.com")
    assert client.post("/api/knowledge/files", json={"path": "../secret"}).status_code == 422
    assert client.post("/api/knowledge/files", json={"path": "a.md"}).status_code == 201
    dup = client.post("/api/knowledge/files", json={"path": "a"})
    assert dup.status_code == 409
    b = client.post("/api/knowledge/files", json={"path": "b"}).json()
    assert client.patch(f"/api/knowledge/files/{b['id']}", json={"path": "a"}).status_code == 409


def test_content_size_limit(client, monkeypatch):
    register(client, "ada@example.com")
    monkeypatch.setattr(knowledge_service, "MAX_FILE_CHARS", 50)
    res = client.post("/api/knowledge/files", json={"path": "big", "content": "x" * 51})
    assert res.status_code == 422
    assert "characters" in res.json()["detail"]


def test_file_count_limit(client, monkeypatch):
    register(client, "ada@example.com")
    monkeypatch.setattr(knowledge_service, "MAX_FILES_PER_USER", 1)
    assert client.post("/api/knowledge/files", json={"path": "one"}).status_code == 201
    assert client.post("/api/knowledge/files", json={"path": "two"}).status_code == 422


def test_search_returns_sources_and_ranks(client):
    register(client, "ada@example.com")
    client.post("/api/knowledge/files", json={"path": "Experience", "content": EXPERIENCE})
    client.post("/api/knowledge/files", json={"path": "Stories", "content": STORIES})

    hits = client.get("/api/knowledge/search",
                      params={"q": "Tell us about your PostgreSQL and FastAPI experience"}).json()
    assert hits, "expected at least one hit"
    top = hits[0]
    assert top["file_path"] == "Experience.md"
    assert top["heading"] == "Experience > Example Corp — Backend Intern"
    assert "«" in top["snippet"]  # matched terms are marked
    assert 0 < top["score"] <= 1

    hits = client.get("/api/knowledge/search",
                      params={"q": "Describe a technical challenge you solved"}).json()
    assert hits[0]["file_path"] == "Stories.md"

    # Operators in the query are harmless; nothing matches gibberish.
    assert client.get("/api/knowledge/search", params={"q": "!&|:*()"}).json() == []
    assert client.get("/api/knowledge/search", params={"q": "zzqx"}).json() == []
    assert client.get("/api/knowledge/search", params={"q": "data", "k": 99}).status_code == 422


def test_templates_are_added_once(client):
    register(client, "ada@example.com")
    first = client.post("/api/knowledge/templates").json()["created"]
    assert "Stories.md" in first and len(first) >= 4
    assert client.post("/api/knowledge/templates").json()["created"] == []
    # Template guidance lives in HTML comments and is never indexed.
    assert client.get("/api/knowledge/search", params={"q": "assistant invents"}).json() == []


def test_import_obsidian_vault(client):
    register(client, "ada@example.com")
    client.post("/api/knowledge/files", json={"path": "Stories", "content": "# Mine\nkeep me"})
    data = _zip({
        "MyVault/Experience.md": EXPERIENCE,
        "MyVault/Stories.md": "# Replaced?\nno",  # existing path: skipped, never overwritten
        "MyVault/Projects/Tracker.md": "# Tracker\nA job tracker.",
        "MyVault/.obsidian/workspace.md": "# internal",
        "MyVault/image.png": b"\x89PNG",
        "MyVault/bad<name>.md": "# x",
        "MyVault/latin1.md": "caf\xe9".encode("latin-1"),
    })
    res = client.post("/api/knowledge/import",
                      files={"file": ("vault.zip", data, "application/zip")})
    assert res.status_code == 200, res.text
    out = res.json()
    assert sorted(out["created"]) == ["Experience.md", "Projects/Tracker.md"]
    assert out["skipped"] == ["Stories.md"]
    assert sorted(out["rejected"]) == ["bad<name>.md", "latin1.md"]

    stories = next(f for f in client.get("/api/knowledge/files").json()
                   if f["path"] == "Stories.md")
    assert "keep me" in client.get(f"/api/knowledge/files/{stories['id']}").json()["content"]


def test_import_rejects_bad_archives(client, monkeypatch):
    register(client, "ada@example.com")
    bad = client.post("/api/knowledge/import", files={"file": ("x.zip", b"not a zip", "application/zip")})
    assert bad.status_code == 422

    # Zip bomb guard: declared uncompressed size is checked before anything is read.
    monkeypatch.setattr(knowledge_service, "MAX_IMPORT_UNCOMPRESSED", 1000)
    bomb = _zip({"big.md": "a" * 5000})
    res = client.post("/api/knowledge/import", files={"file": ("b.zip", bomb, "application/zip")})
    assert res.status_code == 422
    assert client.get("/api/knowledge/files").json() == []
