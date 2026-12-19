"""Subject CRUD, validation, pagination and ownership."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditLog
from tests.conftest import new_client, register_user


def test_subject_crud_and_audit(client, db_session):
    register_user(client)
    created = client.post("/api/v1/subjects", json={"name": "Operating Systems", "description": "  Lectures  "})
    assert created.status_code == 201
    subject = created.json()
    assert subject["name"] == "Operating Systems"
    assert subject["description"] == "Lectures"
    subject_id = subject["id"]

    listed = client.get("/api/v1/subjects")
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 1
    assert [item["id"] for item in body["items"]] == [subject_id]

    fetched = client.get(f"/api/v1/subjects/{subject_id}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Operating Systems"

    patched = client.patch(
        f"/api/v1/subjects/{subject_id}", json={"name": "Operating Systems 2", "description": None}
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Operating Systems 2"
    assert patched.json()["description"] is None

    deleted = client.delete(f"/api/v1/subjects/{subject_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/subjects/{subject_id}").status_code == 404

    actions = set(db_session.execute(select(AuditLog.action)).scalars())
    assert {"subject.create", "subject.update", "subject.delete"} <= actions


def test_subject_pagination(client):
    register_user(client)
    ids = []
    for index in range(3):
        response = client.post("/api/v1/subjects", json={"name": f"Subject {index}"})
        assert response.status_code == 201
        ids.append(response.json()["id"])

    page = client.get("/api/v1/subjects", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 3
    assert page["limit"] == 1
    assert page["offset"] == 1
    assert len(page["items"]) == 1
    assert page["items"][0]["id"] == ids[1]


def test_subject_validation(client):
    register_user(client)
    assert client.post("/api/v1/subjects", json={"name": "   "}).status_code == 422
    assert client.post("/api/v1/subjects", json={"name": "x" * 121}).status_code == 422
    assert client.get("/api/v1/subjects", params={"limit": 500}).status_code == 422


def test_second_user_cannot_read_update_or_delete_subject(app):
    client_a = new_client(app)
    register_user(client_a)
    subject = client_a.post("/api/v1/subjects", json={"name": "Private"}).json()

    client_b = new_client(app)
    register_user(client_b)
    assert client_b.get(f"/api/v1/subjects/{subject['id']}").status_code == 404
    assert client_b.patch(f"/api/v1/subjects/{subject['id']}", json={"name": "Mine"}).status_code == 404
    assert client_b.delete(f"/api/v1/subjects/{subject['id']}").status_code == 404
    assert client_b.get("/api/v1/subjects").json()["items"] == []
