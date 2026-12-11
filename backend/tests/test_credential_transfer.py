"""Credential export and import: formats, encryption, preview/confirm, audit and re-auth."""

import csv
import io
import json
import zipfile
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.models.base import utcnow
from app.models.credential import CredentialAudit
from app.models.user import UserSession
from app.services.credentials import backup, formats
from tests.conftest import register

# Synthetic logins only.
LOGINS = [
    {
        "domain": "careers.example.com",
        "company": "Example Labs",
        "username": "ada@example.com",
        "password": "Synthetic-Pass-1!",
    },
    {
        "domain": "jobs.example.org",
        "company": "=Sample Co",
        "username": "ada2@example.org",
        "password": "-starts-with-dash",
    },
]
PASSPHRASE = "correct horse battery staple"


def seed(client) -> None:
    for login in LOGINS:
        assert client.post("/api/credentials", json=login).status_code == 201


def expire_reauth(app) -> None:
    with app.state.sessionmaker() as db:
        db.execute(update(UserSession).values(last_reauth_at=utcnow() - timedelta(hours=1)))
        db.commit()


def upload(client, path: str, data: bytes, name: str, **form):
    return client.post(path, files={"file": (name, data)}, data=form)


# ---- pure format tests ----


def test_backup_round_trip_and_tamper_detection():
    sealed = backup.seal({"accounts": [1]}, PASSPHRASE, n=backup.MIN_N)
    doc = json.loads(sealed)
    assert PASSPHRASE not in sealed.decode() and "accounts" not in sealed.decode()
    assert backup.open_backup(doc, PASSPHRASE) == {"accounts": [1]}
    with pytest.raises(backup.BackupError, match="Wrong passphrase"):
        backup.open_backup(doc, "wrong passphrase!!")
    tampered = {**doc, "kdf": {**doc["kdf"], "n": backup.MIN_N * 2}}  # header is authenticated
    with pytest.raises(backup.BackupError):
        backup.open_backup(tampered, PASSPHRASE)
    greedy = {**doc, "kdf": {**doc["kdf"], "n": 2**30}}  # bounded KDF cost
    with pytest.raises(backup.BackupError, match="unsupported"):
        backup.open_backup(greedy, PASSPHRASE)
    with pytest.raises(backup.BackupError, match="12"):
        backup.seal({}, "short")


def test_bitwarden_csv_and_json_parse_logins_only():
    rows = [
        formats.BITWARDEN_HEADER,
        [
            "",
            "",
            "login",
            "Example",
            "",
            "",
            "0",
            "https://careers.example.com/login",
            "ada@example.com",
            "pw1",
            "",
        ],
        ["", "", "note", "A note", "text", "", "0", "", "", "", ""],
        ["", "", "login", "No site", "", "", "0", "", "ada@example.com", "pw2", ""],
    ]
    text = "\n".join(",".join(r) for r in rows)
    parsed = formats.parse(text.encode())
    assert parsed.format == "bitwarden_csv"
    assert [(c.domain, c.username) for c in parsed.candidates] == [
        ("careers.example.com", "ada@example.com")
    ]
    assert [r.reason for r in parsed.rejected] == ["Not a login item.", "No website address."]

    doc = {
        "encrypted": False,
        "folders": [],
        "items": [
            {
                "type": 1,
                "name": "Example",
                "login": {
                    "username": "ada@example.com",
                    "password": "pw",
                    "uris": [{"match": None, "uri": "careers.example.com"}],
                },
            },
            {"type": 3, "name": "Card"},
        ],
    }
    parsed = formats.parse(json.dumps(doc).encode())
    assert parsed.format == "bitwarden_json" and len(parsed.candidates) == 1


def test_encrypted_bitwarden_exports_are_refused():
    with pytest.raises(formats.FormatError, match="encrypted"):
        formats.parse(json.dumps({"encrypted": True, "items": []}).encode())
    enc = {
        "items": [
            {
                "type": 1,
                "name": "x",
                "login": {
                    "username": "2.dZwQb9Zasp98dnfpABCD|abc|def",
                    "password": "2.QWERTYUIOPasdf|x|y",
                    "uris": [{"uri": "https://example.com"}],
                },
            }
        ]
    }
    with pytest.raises(formats.FormatError, match="encrypted"):
        formats.parse(json.dumps(enc).encode())


def test_1password_1pux_and_csv():
    data = {
        "accounts": [
            {
                "attrs": {},
                "vaults": [
                    {
                        "attrs": {},
                        "items": [
                            {
                                "categoryUuid": "001",
                                "state": "active",
                                "overview": {
                                    "title": "Example",
                                    "url": "https://careers.example.com",
                                },
                                "details": {
                                    "loginFields": [
                                        {
                                            "designation": "username",
                                            "value": "ada@example.com",
                                            "fieldType": "E",
                                        },
                                        {
                                            "designation": "password",
                                            "value": "pw",
                                            "fieldType": "P",
                                        },
                                    ]
                                },
                            },
                            {
                                "categoryUuid": "001",
                                "state": "archived",
                                "overview": {"title": "Old"},
                                "details": {"loginFields": []},
                            },
                            {
                                "categoryUuid": "003",
                                "overview": {"title": "Secure note"},
                                "details": {},
                            },
                        ],
                    }
                ],
            }
        ]
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("export.attributes", "{}")
        z.writestr("export.data", json.dumps(data))
    parsed = formats.parse(buffer.getvalue())
    assert parsed.format == "1password_1pux"
    assert [c.domain for c in parsed.candidates] == ["careers.example.com"]
    assert sorted(r.reason for r in parsed.rejected) == [
        "Archived in 1Password.",
        "Not a login item.",
    ]

    text = (
        "Title,Url,Username,Password,OTPAuth,Favorite,Archived,Tags,Notes\n"
        'Example,"https://careers.example.com, https://alt.example.com",ada@example.com,'
        "pw,,false,false,,\n"
    )
    parsed = formats.parse(text.encode())
    assert parsed.format == "csv" and parsed.candidates[0].domain == "careers.example.com"


def test_unreadable_or_hostile_files():
    with pytest.raises(formats.FormatError):
        formats.parse(b"\xff\xfe\x00garbage")
    with pytest.raises(formats.FormatError, match="columns"):
        formats.parse(b"a,b,c\n1,2,3\n")
    with pytest.raises(formats.FormatError, match="1Password"):
        formats.parse(b"PK\x03\x04not really a zip")
    # A javascript: URL is not a website.
    parsed = formats.parse(b"name,url,username,password\nx,javascript:alert(1),u,p\n")
    assert parsed.candidates == [] and parsed.rejected[0].reason == "No website address."


def test_csv_export_neutralises_formulas_but_keeps_passwords_exact():
    rows = [formats.ExportRow("=Sample Co", "jobs.example.org", "u@example.org", "-pw=1")]
    out = list(csv.reader(io.StringIO(formats.to_csv(rows, "generic"))))
    assert out[1] == ["'=Sample Co", "https://jobs.example.org", "u@example.org", "-pw=1", ""]


# ---- API ----


def test_transfer_requires_recent_password_check(client, app):
    register(client, "ada@example.com")
    seed(client)
    expire_reauth(app)
    assert (
        client.post("/api/credentials/export/backup", json={"passphrase": PASSPHRASE}).status_code
        == 403
    )
    assert (
        client.post("/api/credentials/export/csv", json={"acknowledge_plaintext": True}).status_code
        == 403
    )
    res = upload(
        client, "/api/credentials/import/preview", b"name,url,username,password\n", "x.csv"
    )
    assert res.status_code == 403 and res.json()["detail"]["code"] == "reauth_required"


def test_csv_export_needs_explicit_acknowledgement_and_is_audited(client, app):
    register(client, "ada@example.com")
    seed(client)
    assert client.post("/api/credentials/export/csv", json={}).status_code == 422
    res = client.post(
        "/api/credentials/export/csv", json={"flavor": "bitwarden", "acknowledge_plaintext": True}
    )
    assert res.status_code == 200
    assert res.headers["cache-control"] == "private, no-store"
    assert "attachment" in res.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(res.text)))
    assert {r["login_password"] for r in rows} == {"Synthetic-Pass-1!", "-starts-with-dash"}
    # Bitwarden CSV round-trips through our own importer.
    assert len(formats.parse(res.content).candidates) == 2
    with app.state.sessionmaker() as db:
        actions = db.scalars(select(CredentialAudit.action)).all()
    assert actions.count("exported_csv") == 2


def test_backup_export_then_import_into_another_account(app):
    from tests.conftest import make_client

    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    seed(alice)
    res = alice.post("/api/credentials/export/backup", json={"passphrase": PASSPHRASE})
    assert res.status_code == 200 and res.headers["cache-control"] == "private, no-store"
    blob = res.content
    assert b"Synthetic-Pass-1!" not in blob and b"ada@example.com" not in blob

    register(bob, "bob@example.com")
    wrong = upload(
        bob, "/api/credentials/import/preview", blob, "b.jabackup", passphrase="not the passphrase"
    )
    assert wrong.status_code == 422 and "Wrong passphrase" in wrong.json()["detail"]

    preview = upload(
        bob, "/api/credentials/import/preview", blob, "b.jabackup", passphrase=PASSPHRASE
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["format"] == "jobapplier_backup"
    assert [e["status"] for e in body["entries"]] == ["new", "new"]
    assert all("Synthetic" not in json.dumps(e) for e in body["entries"])
    assert body["entries"][0]["username"].startswith("a") and "•" in body["entries"][0]["username"]

    done = upload(
        bob, "/api/credentials/import", blob, "b.jabackup", passphrase=PASSPHRASE, selected="0,1"
    )
    assert done.json() == {"imported": 2, "skipped": 0}
    first = bob.get("/api/credentials").json()[0]
    assert bob.post(f"/api/credentials/{first['id']}/reveal").json()["password"] in {
        "Synthetic-Pass-1!",
        "-starts-with-dash",
    }

    # Importing again finds only duplicates.
    again = upload(
        bob, "/api/credentials/import/preview", blob, "b.jabackup", passphrase=PASSPHRASE
    ).json()
    assert {e["status"] for e in again["entries"]} == {"duplicate"}
    nothing = upload(
        bob, "/api/credentials/import", blob, "b.jabackup", passphrase=PASSPHRASE, selected="0,1"
    )
    assert nothing.status_code == 409
    assert len(alice.get("/api/credentials").json()) == 2  # Alice's vault untouched


def test_import_only_selected_and_duplicates_within_file(client, app):
    register(client, "ada@example.com")
    text = (
        "name,url,username,password\n"
        "One,https://a.example.com,u1@example.com,p1\n"
        "Two,https://b.example.com,u2@example.com,p2\n"
        "Two again,https://b.example.com,U2@example.com,p3\n"
    )
    preview = upload(client, "/api/credentials/import/preview", text.encode(), "c.csv").json()
    assert [e["status"] for e in preview["entries"]] == ["new", "new", "duplicate"]
    done = upload(client, "/api/credentials/import", text.encode(), "c.csv", selected="1,2")
    assert done.json() == {"imported": 1, "skipped": 1}
    assert [a["domain"] for a in client.get("/api/credentials").json()] == ["b.example.com"]
    with app.state.sessionmaker() as db:
        assert db.scalars(select(CredentialAudit.action)).all().count("imported") == 1
    bad = upload(client, "/api/credentials/import", text.encode(), "c.csv", selected="x")
    assert bad.status_code == 422


def test_export_with_empty_vault(client):
    register(client, "ada@example.com")
    res = client.post("/api/credentials/export/backup", json={"passphrase": PASSPHRASE})
    assert res.status_code == 409
