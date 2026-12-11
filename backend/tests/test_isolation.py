"""Cross-user isolation. Every private resource added later gets a test here."""

from sqlalchemy import func, select

from app.models.profile import Education
from tests.conftest import make_client, register
from tests.test_profile import FULL_PROFILE


def test_users_only_see_their_own_profile(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")

    alice.put("/api/profile", json={**FULL_PROFILE, "full_name": "Alice"})
    bob.put("/api/profile", json={**FULL_PROFILE, "full_name": "Bob", "education": []})

    assert alice.get("/api/profile").json()["full_name"] == "Alice"
    bob_view = bob.get("/api/profile").json()
    assert bob_view["full_name"] == "Bob"
    assert bob_view["education"] == []


def test_updating_one_profile_never_touches_another(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    alice.put("/api/profile", json=FULL_PROFILE)

    # Bob replaces his (empty) lists. Alice's rows must survive.
    bob.put("/api/profile", json={"education": [], "experiences": [], "projects": []})

    assert len(alice.get("/api/profile").json()["education"]) == 1
    with app.state.sessionmaker() as db:
        assert db.scalar(select(func.count()).select_from(Education)) == 1


def test_client_supplied_ids_are_ignored(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    bob_user = register(bob, "bob@example.com")
    alice.put("/api/profile", json=FULL_PROFILE)

    # Bob tries to smuggle in an owner/user id and row id. Unknown fields are dropped.
    payload = {"education": [{"school": "Hijack U", "user_id": "00000000-0000-0000-0000-000000000000",
                              "id": "00000000-0000-0000-0000-000000000001"}]}
    bob.put("/api/profile", json=payload)

    assert alice.get("/api/profile").json()["education"][0]["school"] == "Example State University"
    assert bob.get("/api/profile").json()["education"][0]["school"] == "Hijack U"
    assert bob_user["id"] != alice.get("/api/auth/me").json()["id"]


def test_session_cookie_belongs_to_one_user(app):
    alice, bob = make_client(app), make_client(app)
    register(alice, "alice@example.com")
    register(bob, "bob@example.com")
    assert alice.get("/api/auth/me").json()["email"] == "alice@example.com"
    assert bob.get("/api/auth/me").json()["email"] == "bob@example.com"
