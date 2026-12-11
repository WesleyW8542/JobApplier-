from sqlalchemy import select

from app.models.user import User, UserSession
from tests.conftest import make_client, register

PASSWORD = "correct-horse-battery"  # synthetic


def test_register_sets_httponly_session_cookie(client):
    res = client.post("/api/auth/register", json={"email": "Ada@Example.com", "password": PASSWORD})
    assert res.status_code == 201
    assert res.json()["email"] == "ada@example.com"  # normalized
    cookie = res.headers["set-cookie"]
    assert "ja_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert client.get("/api/auth/me").json()["email"] == "ada@example.com"


def test_password_is_hashed_and_token_not_stored_raw(client, app):
    client.post("/api/auth/register", json={"email": "ada@example.com", "password": PASSWORD})
    token = client.cookies.get("ja_session")
    with app.state.sessionmaker() as db:
        user = db.scalar(select(User))
        session = db.scalar(select(UserSession))
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    assert session.token_hash != token
    assert len(session.token_hash) == 64


def test_duplicate_email_rejected(client):
    register(client, "ada@example.com")
    res = make_client(client.app).post(
        "/api/auth/register", json={"email": "ADA@example.com", "password": PASSWORD}
    )
    assert res.status_code == 409


def test_short_password_rejected(client):
    res = client.post("/api/auth/register", json={"email": "a@example.com", "password": "short"})
    assert res.status_code == 422


def test_login_logout_flow(client):
    register(client, "ada@example.com")
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401

    res = client.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert res.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_logout_revokes_session_server_side(client):
    register(client, "ada@example.com")
    stolen = client.cookies.get("ja_session")
    client.post("/api/auth/logout")
    # Even if someone kept a copy of the cookie, it no longer works.
    attacker = make_client(client.app)
    attacker.cookies.set("ja_session", stolen)
    assert attacker.get("/api/auth/me").status_code == 401


def test_wrong_password_and_unknown_email_look_identical(client):
    register(client, "ada@example.com")
    other = make_client(client.app)
    wrong = other.post("/api/auth/login", json={"email": "ada@example.com", "password": "x" * 12})
    unknown = other.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x" * 12})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_lockout_after_repeated_failures(client, settings):
    register(client, "ada@example.com")
    other = make_client(client.app)
    for _ in range(settings.max_failed_logins):
        other.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password!"})
    # Locked: even the correct password is refused for now.
    res = other.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    assert res.status_code == 429


def test_garbage_cookie_is_unauthorized(client):
    client.cookies.set("ja_session", "not-a-real-token")
    assert client.get("/api/auth/me").status_code == 401


def test_reauth_requires_correct_password(client):
    register(client, "ada@example.com")
    assert client.post("/api/auth/reauth", json={"password": "wrong-password!"}).status_code == 401
    assert client.post("/api/auth/reauth", json={"password": PASSWORD}).status_code == 204


def test_cross_site_post_is_blocked(client):
    res = client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert res.status_code == 403


def test_trusted_origin_post_is_allowed(client):
    res = client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": PASSWORD},
        headers={"Origin": "http://localhost:3000"},
    )
    assert res.status_code == 201
