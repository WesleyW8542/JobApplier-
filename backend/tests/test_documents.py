from tests.conftest import register
from tests.doc_factory import (
    SAMPLE_RESUME_LINES,
    make_docx,
    make_encrypted_pdf,
    make_macro_docx,
    make_pdf,
    make_plain_zip,
)

PDF = make_pdf(SAMPLE_RESUME_LINES)


def upload(client, data: bytes, kind: str = "resume", name: str = "resume.pdf"):
    return client.post("/api/documents", data={"kind": kind}, files={"file": (name, data, "application/pdf")})


def test_requires_login(client):
    assert upload(client, PDF).status_code == 401
    assert client.get("/api/documents").status_code == 401


def test_upload_pdf_parses_and_suggests(client):
    register(client, "ada@example.com")
    res = upload(client, PDF)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["content_type"] == "application/pdf"
    assert body["parse_status"] == "parsed"
    assert body["extraction_status"] == "pending_review"
    assert body["is_default"] is True  # first resume becomes the default
    assert body["extraction"]["email"]["value"] == "ada@example.com"
    assert "Ada Testperson" in body["text_preview"]


def test_upload_docx(client):
    register(client, "ada@example.com")
    res = upload(client, make_docx(SAMPLE_RESUME_LINES), name="resume.docx")
    assert res.status_code == 201
    assert res.json()["content_type"].endswith("wordprocessingml.document")


def test_file_stored_outside_db_and_downloadable(client, settings):
    register(client, "ada@example.com")
    doc = upload(client, PDF).json()
    stored = list(settings.storage_dir.rglob("*.pdf"))
    assert len(stored) == 1
    res = client.get(f"/api/documents/{doc['id']}/file")
    assert res.status_code == 200
    assert res.content == PDF
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["content-disposition"].startswith("inline")


def test_type_is_detected_from_content_not_name(client):
    register(client, "ada@example.com")
    # A text file renamed to .pdf with a PDF content type is still rejected.
    res = client.post("/api/documents", data={"kind": "resume"},
                      files={"file": ("evil.pdf", b"<script>alert(1)</script>", "application/pdf")})
    assert res.status_code == 422


def test_rejects_macros_zip_and_locked_pdfs(client, settings):
    register(client, "ada@example.com")
    for data in (make_macro_docx(), make_plain_zip(), make_encrypted_pdf()):
        assert upload(client, data).status_code == 422
    assert list(settings.storage_dir.rglob("*.*")) == []  # nothing written for rejected files


def test_rejects_empty_and_oversized(client, settings):
    register(client, "ada@example.com")
    assert upload(client, b"").status_code == 422
    too_big = b"%PDF-1.4\n" + b"0" * (settings.max_upload_bytes + 1)
    assert upload(client, too_big).status_code == 413


def test_duplicate_upload_rejected(client):
    register(client, "ada@example.com")
    assert upload(client, PDF).status_code == 201
    assert upload(client, PDF).status_code == 409


def test_filename_is_sanitized(client, settings):
    register(client, "ada@example.com")
    body = upload(client, PDF, name="..\\..\\..\\windows\\evil.pdf").json()
    assert body["filename"] == "evil.pdf"
    # Stored under our own key in the user's folder, never the client name.
    stored = next(settings.storage_dir.rglob("*.pdf"))
    assert "evil" not in stored.name


def test_default_document_per_kind(client):
    register(client, "ada@example.com")
    first = upload(client, PDF).json()
    second = upload(client, make_docx(SAMPLE_RESUME_LINES), name="v2.docx").json()
    assert first["is_default"] and not second["is_default"]

    client.patch(f"/api/documents/{second['id']}", json={"is_default": True, "label": "SWE v2"})
    docs = {d["id"]: d for d in client.get("/api/documents").json()}
    assert docs[second["id"]]["is_default"] and docs[second["id"]]["label"] == "SWE v2"
    assert not docs[first["id"]]["is_default"]

    # Deleting the default promotes the remaining resume.
    client.delete(f"/api/documents/{second['id']}")
    assert client.get("/api/documents").json()[0]["is_default"] is True


def test_replace_file_keeps_id_and_removes_old_file(client, settings):
    register(client, "ada@example.com")
    doc = upload(client, PDF).json()
    new = make_pdf(["Ada Testperson", "ada.new@example.com"])
    res = client.put(f"/api/documents/{doc['id']}/file", files={"file": ("new.pdf", new, "application/pdf")})
    assert res.status_code == 200
    assert res.json()["id"] == doc["id"]
    assert res.json()["extraction"]["email"]["value"] == "ada.new@example.com"
    assert len(list(settings.storage_dir.rglob("*.pdf"))) == 1


def test_delete_removes_row_and_file(client, settings):
    register(client, "ada@example.com")
    doc = upload(client, PDF).json()
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert client.get(f"/api/documents/{doc['id']}").status_code == 404
    assert list(settings.storage_dir.rglob("*.pdf")) == []


def test_apply_merges_into_profile_without_clobbering(client):
    register(client, "ada@example.com")
    client.put("/api/profile", json={
        "full_name": "Ada T.", "skills": ["python"],
        "education": [{"school": "Example State University", "degree": "B.S."}],
    })
    doc = upload(client, PDF).json()
    res = client.post(f"/api/documents/{doc['id']}/apply", json={
        "email": "ada@example.com",
        "skills": ["Python", "Docker"],
        "education": [{"school": "example state university", "degree": "Bachelor of Science",
                       "end_date": "2028-05", "gpa": "3.85/4.00"}],
    })
    assert res.status_code == 204
    profile = client.get("/api/profile").json()
    assert profile["full_name"] == "Ada T."  # not sent, so untouched
    assert profile["email"] == "ada@example.com"
    assert profile["skills"] == ["python", "Docker"]  # case-insensitive merge
    assert len(profile["education"]) == 1
    edu = profile["education"][0]
    assert edu["degree"] == "B.S."  # existing value kept
    assert edu["end_date"] == "2028-05" and edu["gpa"] == "3.85/4.00"  # gaps filled
    assert client.get(f"/api/documents/{doc['id']}").json()["extraction_status"] == "reviewed"


def test_dismiss_marks_reviewed_without_changes(client):
    register(client, "ada@example.com")
    doc = upload(client, PDF).json()
    assert client.post(f"/api/documents/{doc['id']}/dismiss").status_code == 204
    assert client.get("/api/profile").json()["email"] is None
    assert client.get(f"/api/documents/{doc['id']}").json()["extraction_status"] == "reviewed"


def test_sanitize_filename_unit():
    from app.services.documents.parsing import sanitize_filename

    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\Users\\x\\cv\x00\x1f.pdf") == "cv.pdf"
    assert sanitize_filename("") == "document"
    assert len(sanitize_filename("a" * 500 + ".pdf")) == 200


def test_apply_adds_experience_and_projects_once(client):
    register(client, "ada@example.com")
    doc = upload(client, PDF).json()
    [job] = doc["extraction"]["experiences"]
    assert (job["company"], job["title"]) == ("Example Corp", "Software Engineering Intern")
    body = {
        "location": "Springfield, IL",
        "experiences": [
            {k: job[k] for k in ("company", "title", "start_date", "end_date", "description")}
        ],
        "projects": [{"name": "Widget", "technologies": ["Python"], "url": "https://example.com"}],
    }
    assert client.post(f"/api/documents/{doc['id']}/apply", json=body).status_code == 204
    # Reading the same resume again and applying it again doesn't duplicate entries.
    again = client.post(f"/api/documents/{doc['id']}/extract")
    assert again.status_code == 200 and again.json()["extraction_status"] == "pending_review"
    assert client.post(f"/api/documents/{doc['id']}/apply", json=body).status_code == 204
    profile = client.get("/api/profile").json()
    assert profile["location"] == "Springfield, IL"
    assert [e["company"] for e in profile["experiences"]] == ["Example Corp"]
    assert profile["experiences"][0]["start_date"] == "2026-06"
    assert [p["name"] for p in profile["projects"]] == ["Widget"]


def test_reextract_is_owner_scoped(client):
    register(client, "ada@example.com")
    doc = upload(client, PDF).json()
    client.post("/api/auth/logout")
    register(client, "bob@example.com")
    assert client.post(f"/api/documents/{doc['id']}/extract").status_code == 404
