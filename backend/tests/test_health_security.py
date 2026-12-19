"""Health, security headers, request ids and the consistent error shape."""
from __future__ import annotations

import os

from app.config import pgvector_enabled_from_env


def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "studypilot-backend"}


def test_ready_reports_database_storage_and_pgvector(client):
    response = client.get("/health/ready")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["database"] == "ok"
    assert data["storage"] == "ok"
    is_postgres = os.environ["DATABASE_URL"].startswith("postgresql")
    assert data["pgvector"] is (is_postgres and pgvector_enabled_from_env())


def test_security_headers_and_request_id(client):
    response = client.get("/health", headers={"X-Request-ID": "req-123"})
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"
    assert "Permissions-Policy" in response.headers
    assert response.headers["X-Request-ID"] == "req-123"


def test_request_id_is_generated_when_absent(client):
    response = client.get("/health")
    assert response.headers["X-Request-ID"]


def test_unknown_route_and_method_error_shape(client):
    missing = client.get("/api/v1/does-not-exist")
    assert missing.status_code == 404
    assert missing.json() == {"error": {"code": "not_found", "message": "Resource not found."}}

    wrong_method = client.delete("/health")
    assert wrong_method.status_code == 405
    assert wrong_method.json()["error"]["code"] == "method_not_allowed"


def test_validation_error_does_not_echo_input_values(client):
    secret_password = "LEAK-pw"  # 7 characters: too short, so validation fails
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "person@example.com", "password": secret_password},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"] == "Request validation failed."
    assert secret_password not in response.text
    for detail in body["error"]["details"]:
        assert "message" in detail and "loc" in detail
