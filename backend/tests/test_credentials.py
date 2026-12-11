from datetime import timedelta

from sqlalchemy import select, update

from app.models.base import utcnow
from app.models.credential import CareerAccount, VaultKey
from app.models.user import UserSession
from tests.conftest import register

LOGIN = {"domain": "Careers.Example.com.", "company": "Example Labs", "username": "ada@example.com"}


def create_account(client, data=LOGIN):
    response = client.post("/api/credentials", json=data)
    assert response.status_code == 201, response.text
    return response.json()


def test_generated_credentials_and_audit(client, app):
    register(client, "ada@example.com")
    account = create_account(client)
    assert account["domain"] == "careers.example.com"
    assert "password" not in account and "username" not in account
    assert client.get("/api/credentials").json() == [account]
    path = f"/api/credentials/{account['id']}"
    reveal = client.post(f"{path}/reveal")
    assert reveal.headers["cache-control"] == "private, no-store"
    plaintext = reveal.json()
    password = plaintext["password"]
    assert plaintext["username"] == LOGIN["username"]
    assert len(password) == 24
    for predicate in (str.isupper, str.islower, str.isdigit, lambda char: not char.isalnum()):
        assert any(predicate(char) for char in password)

    with app.state.sessionmaker() as db:
        stored = db.scalar(select(CareerAccount))
        assert password.encode() not in stored.credential_ciphertext
        assert LOGIN["username"].encode() not in stored.credential_ciphertext
        assert db.scalar(select(VaultKey)).wrapped_key

    assert client.post("/api/credentials", json=LOGIN).status_code == 409
    second = create_account(
        client,
        {
            **LOGIN,
            "username": "practice@example.com",
            "password_policy": {"length": 20, "symbols": ""},
        },
    )
    generated = client.post(f"/api/credentials/{second['id']}/reveal").json()["password"]
    assert len(generated) == 20 and generated.isalnum() and generated != password
    assert (
        client.patch(
            path, json={"company": "Example Labs Updated", "password": "fake-vault-passphrase"}
        ).status_code
        == 200
    )
    assert client.post(f"{path}/reveal").json()["password"] == "fake-vault-passphrase"
    assert client.delete(path).status_code == 204
    assert client.post(f"{path}/reveal").status_code == 404
    audit = client.get("/api/credentials/audit").json()
    assert [event["action"] for event in audit if event["account_id"] == account["id"]] == [
        "deleted",
        "revealed",
        "updated",
        "revealed",
        "created",
    ]


def test_vault_rechecks_session_password_and_redacts_invalid_requests(client, app):
    register(client, "ada@example.com")
    account = create_account(client)
    path = f"/api/credentials/{account['id']}"
    with app.state.sessionmaker() as db:
        db.execute(update(UserSession).values(last_reauth_at=utcnow() - timedelta(minutes=15)))
        db.commit()
    response = client.post(f"{path}/reveal")
    assert response.status_code == 403 and response.json()["detail"]["code"] == "reauth_required"
    assert client.delete(path).status_code == 403
    assert (
        client.post("/api/auth/reauth", json={"password": "correct-horse-battery"}).status_code
        == 204
    )
    bad = client.post(
        "/api/credentials",
        json={
            **LOGIN,
            "domain": "https://careers.example.com/path",
            "password": ["synthetic-input"],
        },
    )
    assert bad.status_code == 422
    assert "synthetic-input" not in bad.text
    assert client.post(f"{path}/reveal").status_code == 200
