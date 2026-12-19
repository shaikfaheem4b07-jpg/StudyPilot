"""Second-user isolation: walk every route that takes a user-owned id."""
from __future__ import annotations

from sqlalchemy import select

from app.models import Document, DocumentChunk
from tests.conftest import SAMPLE_PAGES, make_pdf, new_client, register_user, upload_pdf


def _ingest(client) -> dict:
    response = upload_pdf(client, make_pdf(SAMPLE_PAGES), filename="a-notes.pdf")
    assert response.status_code == 202
    doc = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert doc["status"] == "ready"
    return doc


def test_second_user_walk_gets_404_for_every_owned_route(app):
    client_a = new_client(app)
    register_user(client_a, email="alice@example.com")
    subject = client_a.post("/api/v1/subjects", json={"name": "Alice subject"}).json()
    doc = _ingest(client_a)
    conversation = client_a.post(
        "/api/v1/conversations", json={"title": "Alice chat", "document_ids": [doc["id"]]}
    ).json()
    message = client_a.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "What is round robin scheduling?"},
    )
    assert message.status_code == 200
    quiz = client_a.post(
        "/api/v1/quizzes", json={"document_ids": [doc["id"]], "question_count": 3}
    ).json()
    deck = client_a.post(
        "/api/v1/flashcards/decks", json={"document_ids": [doc["id"]], "card_count": 5}
    ).json()
    card_id = deck["cards"][0]["id"]

    client_b = new_client(app)
    register_user(client_b, email="bob@example.com")

    owned_routes = [
        ("GET", f"/api/v1/subjects/{subject['id']}", None),
        ("PATCH", f"/api/v1/subjects/{subject['id']}", {"name": "Stolen"}),
        ("DELETE", f"/api/v1/subjects/{subject['id']}", None),
        ("GET", f"/api/v1/documents/{doc['id']}", None),
        ("PATCH", f"/api/v1/documents/{doc['id']}", {"filename": "stolen.pdf"}),
        ("DELETE", f"/api/v1/documents/{doc['id']}", None),
        ("GET", f"/api/v1/documents/{doc['id']}/pages/1", None),
        ("POST", f"/api/v1/documents/{doc['id']}/summary", None),
        ("POST", f"/api/v1/documents/{doc['id']}/reprocess", None),
        ("GET", f"/api/v1/conversations/{conversation['id']}", None),
        ("PATCH", f"/api/v1/conversations/{conversation['id']}", {"title": "Stolen"}),
        ("DELETE", f"/api/v1/conversations/{conversation['id']}", None),
        ("POST", f"/api/v1/conversations/{conversation['id']}/messages", {"content": "Hello"}),
        ("POST", "/api/v1/conversations", {"title": "Attach", "document_ids": [doc["id"]]}),
        ("GET", f"/api/v1/quizzes/{quiz['id']}", None),
        ("DELETE", f"/api/v1/quizzes/{quiz['id']}", None),
        (
            "POST",
            f"/api/v1/quizzes/{quiz['id']}/attempts",
            {"answers": [{"question_id": quiz["questions"][0]["id"], "selected_index": 0}]},
        ),
        ("POST", "/api/v1/quizzes", {"document_ids": [doc["id"]], "question_count": 3}),
        ("GET", f"/api/v1/flashcards/decks/{deck['id']}", None),
        ("DELETE", f"/api/v1/flashcards/decks/{deck['id']}", None),
        (
            "POST",
            f"/api/v1/flashcards/decks/{deck['id']}/cards",
            {"front": "Stolen", "back": "Card"},
        ),
        ("DELETE", f"/api/v1/flashcards/decks/{deck['id']}/cards/{card_id}", None),
        ("POST", f"/api/v1/flashcards/cards/{card_id}/reviews", {"quality": 4}),
        ("POST", "/api/v1/flashcards/decks", {"document_ids": [doc["id"]], "card_count": 5}),
        ("GET", "/api/v1/search", None),
    ]
    for method, url, payload in owned_routes:
        if url == "/api/v1/search":
            response = client_b.get(url, params={"q": "round robin", "document_id": doc["id"]})
        else:
            response = client_b.request(method, url, json=payload)
        assert response.status_code == 404, f"{method} {url} -> {response.status_code} {response.text}"
        assert response.json()["error"]["code"] == "not_found"

    # Uploads cannot be attached to another user's subject either.
    foreign_upload = upload_pdf(
        client_b, make_pdf(SAMPLE_PAGES), filename="b.pdf", subject_id=subject["id"]
    )
    assert foreign_upload.status_code == 404

    # Updating an own conversation with another user's document fails and leaves it unchanged.
    own_conversation = client_b.post("/api/v1/conversations", json={"title": "Bob chat"}).json()
    foreign_attach = client_b.patch(
        f"/api/v1/conversations/{own_conversation['id']}", json={"document_ids": [doc["id"]]}
    )
    assert foreign_attach.status_code == 404
    assert (
        client_b.get(f"/api/v1/conversations/{own_conversation['id']}").json()["document_ids"] == []
    )

    # Listing and global search never leak the other user's data.
    assert client_b.get("/api/v1/subjects").json()["items"] == []
    assert client_b.get("/api/v1/documents").json()["items"] == []
    conversation_items = client_b.get("/api/v1/conversations").json()["items"]
    assert [item["id"] for item in conversation_items] == [own_conversation["id"]]
    assert client_b.get("/api/v1/search", params={"q": "round robin"}).json()["hits"] == []
    assert client_b.get("/api/v1/quizzes").json()["items"] == []
    assert client_b.get("/api/v1/flashcards/decks").json()["items"] == []
    assert client_b.get("/api/v1/flashcards/queue").json()["items"] == []
    assert client_b.get("/api/v1/flashcards/history").json()["items"] == []
    assert client_b.get("/api/v1/mastery").json()["items"] == []

    # Alice still has everything intact.
    assert client_a.get(f"/api/v1/documents/{doc['id']}").json()["status"] == "ready"
    assert len(client_a.get(f"/api/v1/conversations/{conversation['id']}").json()["messages"]) == 2


def test_chunk_rows_belong_to_document_owner(app, db_session):
    client = new_client(app)
    user = register_user(client)
    doc = _ingest(client)
    chunk_owner_ids = set(
        str(owner_id)
        for owner_id in db_session.execute(
            select(DocumentChunk.owner_id).where(DocumentChunk.document_id == doc["id"])
        ).scalars()
    )
    assert chunk_owner_ids == {user.id}
    stored = db_session.execute(select(Document).where(Document.id == doc["id"])).scalar_one()
    assert stored.status == "ready"
