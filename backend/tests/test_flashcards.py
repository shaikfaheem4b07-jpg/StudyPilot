"""Flashcards, SM-2 scheduling, review history, the due queue and mastery."""
from __future__ import annotations

from sqlalchemy import func, select

from app.models import (
    Flashcard,
    FlashcardDeck,
    FlashcardReview,
    QuizQuestion,
)
from app.study.sm2 import Sm2State, schedule
from tests.conftest import SAMPLE_PAGES, make_pdf, new_client, register_user, upload_pdf


def _ready_document(client, filename="os-notes.pdf", **data) -> dict:
    response = upload_pdf(client, make_pdf(SAMPLE_PAGES), filename=filename, **data)
    assert response.status_code == 202, response.text
    document = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert document["status"] == "ready"
    return document


def _create_deck(client, **payload) -> dict:
    response = client.post("/api/v1/flashcards/decks", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_sm2_schedule_follows_the_standard_steps():
    first = schedule(Sm2State(), 4)
    assert (first.interval_days, first.repetitions, first.lapsed) == (1, 1, False)
    assert first.ease == 2.5

    second = schedule(Sm2State(ease=first.ease, interval_days=1, repetitions=1), 4)
    assert (second.interval_days, second.repetitions) == (6, 2)

    third = schedule(Sm2State(ease=second.ease, interval_days=6, repetitions=2), 4)
    assert (third.interval_days, third.repetitions) == (15, 3)

    easy = schedule(Sm2State(), 5)
    assert easy.ease == 2.6

    failed = schedule(Sm2State(ease=2.5, interval_days=15, repetitions=3), 1)
    assert (failed.interval_days, failed.repetitions, failed.lapsed) == (1, 0, True)
    assert failed.ease < 2.5

    floor = schedule(Sm2State(ease=1.3, interval_days=1, repetitions=1), 0)
    assert floor.ease == 1.3

    try:
        schedule(Sm2State(), 6)
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("an out-of-range quality must fail")


def test_deck_generation_cards_and_due_queue(client):
    register_user(client)
    document = _ready_document(client)
    deck = _create_deck(client, document_ids=[document["id"]], card_count=5)

    assert deck["title"].startswith("Deck:")
    assert deck["document_ids"] == [document["id"]]
    assert deck["cards_total"] == 5
    assert deck["due_count"] == 5
    assert len(deck["cards"]) == 5
    for card in deck["cards"]:
        assert card["front"].startswith('Fill in the blank: "')
        assert "____" in card["front"]
        assert card["back"]
        assert card["back"] not in card["front"]
        assert card["filename"] == "os-notes.pdf"
        assert 1 <= card["page"] <= 3
        assert card["ease_factor"] == 2.5
        assert card["interval_days"] == 0
        assert card["repetitions"] == 0
        assert card["lapses"] == 0

    listed = client.get("/api/v1/flashcards/decks").json()
    assert listed["total"] == 1
    assert listed["items"][0]["cards_total"] == 5
    assert listed["items"][0]["due_count"] == 5

    detail = client.get(f"/api/v1/flashcards/decks/{deck['id']}").json()
    assert [card["id"] for card in detail["cards"]] == [card["id"] for card in deck["cards"]]

    queue = client.get("/api/v1/flashcards/queue").json()
    assert queue["total"] == 5
    assert len(queue["items"]) == 5
    assert queue["items"][0]["deck_id"] == deck["id"]
    assert queue["items"][0]["deck_title"] == deck["title"]
    assert queue["items"][0]["back"]

    limited = client.get("/api/v1/flashcards/queue", params={"limit": 2}).json()
    assert len(limited["items"]) == 2
    assert limited["total"] == 5


def test_generation_is_deterministic_and_rejects_bad_counts(client):
    register_user(client)
    document = _ready_document(client)
    first = _create_deck(client, document_ids=[document["id"]], card_count=5)
    second = _create_deck(client, document_ids=[document["id"]], card_count=5)
    assert [card["front"] for card in first["cards"]] == [card["front"] for card in second["cards"]]

    too_few = client.post(
        "/api/v1/flashcards/decks", json={"document_ids": [document["id"]], "card_count": 4}
    )
    assert too_few.status_code == 422
    too_many = client.post(
        "/api/v1/flashcards/decks", json={"document_ids": [document["id"]], "card_count": 51}
    )
    assert too_many.status_code == 422


def test_review_updates_schedule_and_history(client, db_session):
    register_user(client)
    document = _ready_document(client)
    deck = _create_deck(client, document_ids=[document["id"]], card_count=5)
    card_id = deck["cards"][0]["id"]

    good = client.post(f"/api/v1/flashcards/cards/{card_id}/reviews", json={"quality": 5})
    assert good.status_code == 201, good.text
    body = good.json()
    assert body["card"]["interval_days"] == 1
    assert body["card"]["repetitions"] == 1
    assert body["card"]["ease_factor"] == 2.6
    assert body["card"]["last_reviewed_at"] is not None
    assert body["review"]["rating"] == 5
    assert body["review"]["deck_id"] == deck["id"]
    assert body["review"]["front"] == deck["cards"][0]["front"]

    queue = client.get("/api/v1/flashcards/queue").json()
    assert queue["total"] == 4
    assert card_id not in [item["id"] for item in queue["items"]]

    history = client.get("/api/v1/flashcards/history").json()
    assert history["total"] == 1
    assert history["items"][0]["rating"] == 5
    assert history["items"][0]["card_id"] == card_id

    failed = client.post(f"/api/v1/flashcards/cards/{card_id}/reviews", json={"quality": 1})
    assert failed.status_code == 201
    assert failed.json()["card"]["repetitions"] == 0
    assert failed.json()["card"]["lapses"] == 1
    assert failed.json()["card"]["interval_days"] == 1

    assert db_session.execute(select(func.count()).select_from(FlashcardReview)).scalar_one() == 2
    stored = db_session.execute(select(Flashcard).where(Flashcard.id == card_id)).scalar_one()
    assert stored.lapses == 1
    assert stored.ease_factor < 2.6

    assert client.post(
        f"/api/v1/flashcards/cards/{card_id}/reviews", json={"quality": 6}
    ).status_code == 422


def test_manual_cards_delete_and_deck_cascade(client, db_session):
    register_user(client)
    document = _ready_document(client)
    deck = _create_deck(client, document_ids=[document["id"]], card_count=5)

    added = client.post(
        f"/api/v1/flashcards/decks/{deck['id']}/cards",
        json={"front": "What does an inode store?", "back": "File metadata."},
    )
    assert added.status_code == 201
    card = added.json()
    assert card["front"] == "What does an inode store?"
    assert card["filename"] is None

    after_add = client.get(f"/api/v1/flashcards/decks/{deck['id']}").json()
    assert after_add["cards_total"] == 6

    removed = client.delete(f"/api/v1/flashcards/decks/{deck['id']}/cards/{card['id']}")
    assert removed.status_code == 204
    assert client.get(f"/api/v1/flashcards/decks/{deck['id']}").json()["cards_total"] == 5
    assert client.delete(
        f"/api/v1/flashcards/decks/{deck['id']}/cards/{card['id']}"
    ).status_code == 404

    first_card = deck["cards"][0]["id"]
    assert client.post(
        f"/api/v1/flashcards/cards/{first_card}/reviews", json={"quality": 4}
    ).status_code == 201
    assert client.delete(f"/api/v1/flashcards/decks/{deck['id']}").status_code == 204
    for model in (FlashcardDeck, Flashcard, FlashcardReview):
        assert db_session.execute(select(func.count()).select_from(model)).scalar_one() == 0


def test_flashcards_are_scoped_to_the_owner(app):
    client_a = new_client(app)
    register_user(client_a, email="deck-a@example.com")
    document = _ready_document(client_a)
    deck = _create_deck(client_a, document_ids=[document["id"]], card_count=5)
    card_id = deck["cards"][0]["id"]

    client_b = new_client(app)
    register_user(client_b, email="deck-b@example.com")
    assert client_b.get(f"/api/v1/flashcards/decks/{deck['id']}").status_code == 404
    assert client_b.delete(f"/api/v1/flashcards/decks/{deck['id']}").status_code == 404
    assert client_b.get(f"/api/v1/flashcards/decks/{deck['id']}").json()["error"]["code"] == "not_found"
    assert client_b.get("/api/v1/flashcards/decks").json()["items"] == []
    assert client_b.get("/api/v1/flashcards/queue").json()["items"] == []
    assert client_b.get("/api/v1/flashcards/history").json()["items"] == []
    assert client_b.post(
        f"/api/v1/flashcards/cards/{card_id}/reviews", json={"quality": 4}
    ).status_code == 404
    assert client_b.post(
        f"/api/v1/flashcards/decks/{deck['id']}/cards",
        json={"front": "Stolen", "back": "Card"},
    ).status_code == 404
    assert client_b.post(
        "/api/v1/flashcards/decks",
        json={"document_ids": [document["id"]], "card_count": 5},
    ).status_code == 404
    assert client_a.get("/api/v1/flashcards/queue").json()["total"] == 5


def test_subject_deck_and_honest_content_errors(client):
    register_user(client)
    subject = client.post("/api/v1/subjects", json={"name": "Operating systems"}).json()
    with_subject = _ready_document(client, filename="os.pdf", subject_id=subject["id"])
    _ready_document(client, filename="other.pdf")

    deck = _create_deck(client, subject_id=subject["id"], card_count=5)
    assert deck["subject_id"] == subject["id"]
    assert deck["document_ids"] == [with_subject["id"]]
    assert deck["title"] == "Deck: Operating systems"
    assert all(card["filename"] == "os.pdf" for card in deck["cards"])

    fresh = new_client(client.app)
    register_user(fresh, email="no-docs@example.com")
    empty = fresh.post("/api/v1/flashcards/decks", json={"document_ids": [], "card_count": 5})
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "no_ready_documents"

    tiny = upload_pdf(client, make_pdf(["Short page. One small sentence."]), filename="tiny.pdf").json()
    small = client.post(
        "/api/v1/flashcards/decks", json={"document_ids": [tiny["id"]], "card_count": 5}
    )
    assert small.status_code == 422
    assert small.json()["error"]["code"] == "not_enough_content"

    failing = upload_pdf(client, b"%PDF-1.4\nbroken\n", filename="broken.pdf").json()
    not_ready = client.post(
        "/api/v1/flashcards/decks", json={"document_ids": [failing["id"]], "card_count": 5}
    )
    assert not_ready.status_code == 409
    assert not_ready.json()["error"]["code"] == "document_not_ready"


def test_mastery_combines_quiz_scores_and_reviews(client, db_session):
    register_user(client)
    subject = client.post("/api/v1/subjects", json={"name": "Operating systems"}).json()
    document = _ready_document(client, subject_id=subject["id"])
    quiz = client.post(
        "/api/v1/quizzes",
        json={"subject_id": subject["id"], "question_count": 3},
    ).json()
    correct_indexes = {
        str(row.id): row.correct_index
        for row in db_session.execute(
            select(QuizQuestion).where(QuizQuestion.quiz_id == quiz["id"])
        ).scalars()
    }
    perfect = [
        {
            "question_id": question["id"],
            "selected_index": correct_indexes[question["id"]],
        }
        for question in quiz["questions"]
    ]
    attempt = client.post(f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": perfect})
    assert attempt.status_code == 201
    assert attempt.json()["percent"] == 100

    deck = _create_deck(client, subject_id=subject["id"], card_count=5)
    reviewed = client.post(
        f"/api/v1/flashcards/cards/{deck['cards'][0]['id']}/reviews", json={"quality": 1}
    )
    assert reviewed.status_code == 201

    mastery = client.get("/api/v1/mastery").json()
    assert mastery["threshold"] == 60
    assert len(mastery["items"]) == 1
    item = mastery["items"][0]
    assert item["subject_id"] == subject["id"]
    assert item["subject_name"] == "Operating systems"
    assert item["quiz_attempts"] == 1
    assert item["quiz_correct"] == 3
    assert item["quiz_total"] == 3
    assert item["quiz_percent"] == 100
    assert item["reviews"] == 1
    assert item["review_successes"] == 0
    assert item["review_lapses"] == 1
    assert item["cards_total"] == 5
    assert item["cards_due"] == 4
    assert item["mastery_percent"] == 75


def test_mastery_is_private_and_orders_weak_topics_first(client):
    register_user(client)
    strong = client.post("/api/v1/subjects", json={"name": "Strong"}).json()
    weak = client.post("/api/v1/subjects", json={"name": "Weak"}).json()
    _ready_document(client, filename="strong.pdf", subject_id=strong["id"])
    _ready_document(client, filename="weak.pdf", subject_id=weak["id"])

    strong_deck = _create_deck(client, subject_id=strong["id"], card_count=5)
    for card in strong_deck["cards"]:
        assert client.post(
            f"/api/v1/flashcards/cards/{card['id']}/reviews", json={"quality": 5}
        ).status_code == 201

    weak_deck = _create_deck(client, subject_id=weak["id"], card_count=5)
    assert client.post(
        f"/api/v1/flashcards/cards/{weak_deck['cards'][0]['id']}/reviews", json={"quality": 1}
    ).status_code == 201

    items = client.get("/api/v1/mastery").json()["items"]
    assert [item["subject_name"] for item in items] == ["Weak", "Strong"]
    assert items[0]["mastery_percent"] == 0
    assert items[1]["mastery_percent"] == 100
    assert items[1]["cards_due"] == 0
    assert items[1]["reviews"] == 5
    assert items[0]["cards_due"] == 4

    other = new_client(client.app)
    register_user(other, email="mastery-other@example.com")
    assert other.get("/api/v1/mastery").json()["items"] == []
