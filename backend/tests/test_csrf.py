"""CSRF origin check on unsafe methods."""
from __future__ import annotations

from tests.conftest import ORIGIN, new_client


def test_unsafe_request_without_origin_is_rejected(app):
    client = new_client(app)
    client.headers.pop("Origin", None)
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "no-origin@example.com", "password": "correct-horse-9"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_origin_missing"


def test_cross_site_origin_is_rejected(app):
    client = new_client(app)
    client.headers["Origin"] = "https://evil.example"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "bad-origin@example.com", "password": "correct-horse-9"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_origin_invalid"


def test_null_origin_is_rejected(app):
    client = new_client(app)
    client.headers["Origin"] = "null"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "null-origin@example.com", "password": "correct-horse-9"},
    )
    assert response.status_code == 403


def test_allowed_origin_header_is_accepted(app):
    client = new_client(app)
    client.headers["Origin"] = "http://localhost:5173"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "allowed@example.com", "password": "correct-horse-9"},
    )
    assert response.status_code == 201


def test_same_origin_referer_is_accepted(app):
    client = new_client(app)
    client.headers.pop("Origin", None)
    client.headers["Referer"] = f"{ORIGIN}/app/chat"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "referer@example.com", "password": "correct-horse-9"},
    )
    assert response.status_code == 201


def test_safe_methods_need_no_origin(app):
    client = new_client(app)
    client.headers.pop("Origin", None)
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
