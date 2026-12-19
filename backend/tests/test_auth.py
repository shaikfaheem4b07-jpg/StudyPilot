"""Registration, login, sessions, throttling and profile."""
from __future__ import annotations

import hashlib

from sqlalchemy import select

from app.models import AuditLog, Profile, User, UserSession
from tests.conftest import new_client, register_user


def test_register_creates_user_profile_and_session_cookie(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "New.Student@Example.COM", "password": "correct-horse-9", "display_name": "Ada"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "new.student@example.com"
    assert body["display_name"] == "Ada"
    set_cookie = response.headers["set-cookie"]
    assert "sp_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Path=/" in set_cookie

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "new.student@example.com"
    assert me.json()["display_name"] == "Ada"


def test_default_display_name_comes_from_email(client):
    response = client.post(
        "/api/v1/auth/register", json={"email": "grace.hopper@example.com", "password": "correct-horse-9"}
    )
    assert response.json()["display_name"] == "grace.hopper"


def test_password_and_session_token_are_stored_hashed(client, db_session):
    register_user(client, email="hash@example.com", password="plain-text-password-1")
    user = db_session.execute(select(User).where(User.email == "hash@example.com")).scalar_one()
    assert user.password_hash.startswith("$argon2id$")
    assert "plain-text-password-1" not in user.password_hash
    profile = db_session.execute(select(Profile).where(Profile.user_id == user.id)).scalar_one()
    assert profile.display_name == "Test Student"

    session = db_session.execute(select(UserSession).where(UserSession.user_id == user.id)).scalar_one()
    raw_cookie = client.cookies.get("sp_session")
    assert raw_cookie
    assert session.token_hash != raw_cookie
    assert session.token_hash == hashlib.sha256(raw_cookie.encode()).hexdigest()
    assert len(session.token_hash) == 64


def test_register_validation_and_duplicate_email(client):
    register_user(client, email="dupe@example.com")
    duplicate = client.post(
        "/api/v1/auth/register", json={"email": "DUPE@example.com", "password": "another-password-1"}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_taken"

    invalid = client.post(
        "/api/v1/auth/register", json={"email": "not-an-email", "password": "correct-horse-9"}
    )
    assert invalid.status_code == 422

    short = client.post(
        "/api/v1/auth/register", json={"email": "short@example.com", "password": "short"}
    )
    assert short.status_code == 422


def test_login_logout_and_invalid_credentials(app):
    client = new_client(app)
    register_user(client, email="login@example.com", password="correct-horse-9")
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401

    wrong = client.post(
        "/api/v1/auth/login", json={"email": "login@example.com", "password": "wrong-password"}
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "invalid_credentials"

    unknown = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "correct-horse-9"}
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "invalid_credentials"

    good = client.post(
        "/api/v1/auth/login", json={"email": "LOGIN@example.com", "password": "correct-horse-9"}
    )
    assert good.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200


def test_login_rotates_session_and_revokes_previous_cookie(app, db_session):
    client = new_client(app)
    register_user(client, email="rotate@example.com")
    first_cookie = client.cookies.get("sp_session")

    login = client.post(
        "/api/v1/auth/login", json={"email": "rotate@example.com", "password": "correct-horse-9"}
    )
    assert login.status_code == 200
    second_cookie = client.cookies.get("sp_session")
    assert second_cookie and second_cookie != first_cookie

    old_client = new_client(app)
    old_client.cookies.set("sp_session", first_cookie)
    assert old_client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 200

    sessions = list(db_session.execute(select(UserSession)).scalars())
    assert len(sessions) == 2
    assert sum(1 for s in sessions if s.revoked_at is not None) == 1


def test_logout_all_revokes_every_session(app):
    client_one = new_client(app)
    register_user(client_one, email="multi@example.com")
    client_two = new_client(app)
    assert (
        client_two.post(
            "/api/v1/auth/login", json={"email": "multi@example.com", "password": "correct-horse-9"}
        ).status_code
        == 200
    )
    assert client_one.get("/api/v1/auth/me").status_code == 200
    assert client_two.get("/api/v1/auth/me").status_code == 200

    assert client_two.post("/api/v1/auth/logout-all").status_code == 204
    assert client_one.get("/api/v1/auth/me").status_code == 401
    assert client_two.get("/api/v1/auth/me").status_code == 401


def test_me_requires_valid_session(app):
    client = new_client(app)
    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "not_authenticated"

    client.cookies.set("sp_session", "not-a-real-token")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_login_throttling_blocks_after_failures_and_resets_on_success(app):
    client = new_client(app)
    register_user(client, email="throttle@example.com", password="correct-horse-9")
    client.post("/api/v1/auth/logout")

    for _ in range(5):
        response = client.post(
            "/api/v1/auth/login", json={"email": "throttle@example.com", "password": "wrong-password"}
        )
        assert response.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login", json={"email": "throttle@example.com", "password": "correct-horse-9"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    assert int(blocked.headers["Retry-After"]) > 0

    # A successful sign-in clears earlier failures for the next attempts.
    second = new_client(app)
    register_user(second, email="throttle2@example.com", password="correct-horse-9")
    second.post("/api/v1/auth/logout")
    for _ in range(4):
        second.post(
            "/api/v1/auth/login", json={"email": "throttle2@example.com", "password": "wrong-password"}
        )
    assert (
        second.post(
            "/api/v1/auth/login", json={"email": "throttle2@example.com", "password": "correct-horse-9"}
        ).status_code
        == 200
    )
    second.post("/api/v1/auth/logout")
    one_more = second.post(
        "/api/v1/auth/login", json={"email": "throttle2@example.com", "password": "wrong-password"}
    )
    assert one_more.status_code == 401


def test_audit_log_records_auth_events_without_secrets(client, db_session):
    register_user(client, email="audit@example.com", password="correct-horse-9")
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "audit@example.com", "password": "wrong-password-77"})
    client.post("/api/v1/auth/login", json={"email": "audit@example.com", "password": "correct-horse-9"})

    rows = list(db_session.execute(select(AuditLog)).scalars())
    actions = {row.action for row in rows}
    assert {"auth.register", "auth.logout", "auth.login_failed", "auth.login"} <= actions
    serialized = " ".join(f"{row.action} {row.meta}" for row in rows)
    assert "correct-horse-9" not in serialized
    assert "wrong-password-77" not in serialized
    assert "audit@example.com" not in serialized


def test_profile_update(client):
    register_user(client)
    updated = client.patch("/api/v1/profile", json={"display_name": "  New Name  "})
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "New Name"
    assert client.get("/api/v1/auth/me").json()["display_name"] == "New Name"
    assert client.patch("/api/v1/profile", json={"display_name": "   "}).status_code == 422
    assert client.patch("/api/v1/profile", json={"display_name": "x" * 81}).status_code == 422
