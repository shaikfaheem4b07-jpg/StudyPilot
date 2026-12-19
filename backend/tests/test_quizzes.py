"""Extractive quiz generation, scoring, ownership and honest failures."""
from __future__ import annotations

from sqlalchemy import func, select

from app.models import Document, Quiz, QuizAnswer, QuizAttempt, QuizQuestion
from tests.conftest import SAMPLE_PAGES, make_pdf, new_client, register_user, upload_pdf


def _ready_document(client, filename="os-notes.pdf", **data) -> dict:
    response = upload_pdf(client, make_pdf(SAMPLE_PAGES), filename=filename, **data)
    assert response.status_code == 202, response.text
    document = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert document["status"] == "ready"
    return document


def _create_quiz(client, **payload) -> dict:
    response = client.post("/api/v1/quizzes", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _answers_for(quiz: dict, choose: str = "first") -> list[dict]:
    answers = []
    for index, question in enumerate(quiz["questions"]):
        if choose == "first":
            selected = 0
        elif choose == "rotating":
            selected = index % len(question["options"])
        else:
            selected = 0
        answers.append({"question_id": question["id"], "selected_index": selected})
    return answers


def test_generation_from_documents_hides_the_answer_key(client, db_session):
    register_user(client)
    document = _ready_document(client)

    quiz = _create_quiz(
        client, document_ids=[document["id"]], question_count=4
    )
    assert quiz["mode"] == "extractive"
    assert quiz["question_count"] == 4
    assert len(quiz["questions"]) == 4
    assert quiz["document_ids"] == [document["id"]]
    assert quiz["stats"] == {"attempts": 0, "best_percent": None, "last_percent": None}
    assert quiz["title"].startswith("Quiz:")

    for question in quiz["questions"]:
        assert "____" in question["prompt"]
        assert len(question["options"]) == 4
        assert len(set(question["options"])) == 4
        assert question["filename"] == "os-notes.pdf"
        assert 1 <= question["page"] <= 3
        assert "correct_index" not in question
        assert "explanation" not in question

    stored = db_session.execute(select(QuizQuestion).order_by(QuizQuestion.ordinal)).scalars().all()
    assert len(stored) == 4
    assert [row.ordinal for row in stored] == [0, 1, 2, 3]
    for row in stored:
        assert 0 <= row.correct_index < len(row.options)
        assert row.snippet in row.explanation
        assert "____" in row.prompt

    listed = client.get("/api/v1/quizzes").json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == quiz["id"]
    assert listed["items"][0]["stats"]["attempts"] == 0

    detail = client.get(f"/api/v1/quizzes/{quiz['id']}").json()
    assert detail["questions"] == quiz["questions"]


def test_generation_is_deterministic_for_the_same_request(client):
    register_user(client)
    document = _ready_document(client)
    first = _create_quiz(client, document_ids=[document["id"]], question_count=4)
    second = _create_quiz(client, document_ids=[document["id"]], question_count=4)
    assert [q["prompt"] for q in first["questions"]] == [q["prompt"] for q in second["questions"]]
    assert [q["options"] for q in first["questions"]] == [q["options"] for q in second["questions"]]


def test_submission_scores_each_question_and_shows_the_source(client, db_session):
    register_user(client)
    document = _ready_document(client)
    quiz = _create_quiz(client, document_ids=[document["id"]], question_count=4)
    stored = {
        str(row.id): row
        for row in db_session.execute(
            select(QuizQuestion).where(QuizQuestion.quiz_id == quiz["id"])
        ).scalars()
    }

    # Answer question 0 correctly and the rest with a deliberately wrong option.
    answers = []
    for index, question in enumerate(quiz["questions"]):
        correct = stored[question["id"]].correct_index
        selected = correct if index == 0 else (correct + 1) % len(question["options"])
        answers.append({"question_id": question["id"], "selected_index": selected})

    response = client.post(f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": answers})
    assert response.status_code == 201, response.text
    attempt = response.json()
    assert attempt["score_correct"] == 1
    assert attempt["score_total"] == 4
    assert attempt["percent"] == 25
    assert len(attempt["results"]) == 4
    first = attempt["results"][0]
    assert first["is_correct"] is True
    assert first["correct_index"] == stored[first["question_id"]].correct_index
    assert first["explanation"].startswith("The source sentence is:")
    assert first["filename"] == "os-notes.pdf"
    assert 1 <= first["page"] <= 3
    assert attempt["results"][1]["is_correct"] is False

    assert db_session.execute(select(func.count()).select_from(QuizAttempt)).scalar_one() == 1
    assert db_session.execute(select(func.count()).select_from(QuizAnswer)).scalar_one() == 4

    listed = client.get("/api/v1/quizzes").json()["items"][0]
    assert listed["stats"] == {"attempts": 1, "best_percent": 25, "last_percent": 25}

    # A second, perfect attempt becomes the best score and the last score.
    perfect = [
        {"question_id": item["question_id"], "selected_index": item["correct_index"]}
        for item in attempt["results"]
    ]
    second = client.post(f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": perfect})
    assert second.status_code == 201
    assert second.json()["percent"] == 100
    stats = client.get(f"/api/v1/quizzes/{quiz['id']}").json()["stats"]
    assert stats == {"attempts": 2, "best_percent": 100, "last_percent": 100}

    history = client.get(f"/api/v1/quizzes/{quiz['id']}/attempts")
    assert history.status_code == 405


def test_submission_rejects_incomplete_duplicate_and_foreign_answers(client, db_session):
    register_user(client)
    document = _ready_document(client)
    quiz = _create_quiz(client, document_ids=[document["id"]], question_count=3)
    answers = _answers_for(quiz)

    incomplete = client.post(
        f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": answers[:2]}
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["error"]["code"] == "incomplete_answers"

    duplicate = [answers[0], answers[0], answers[1]]
    repeated = client.post(
        f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": duplicate}
    )
    assert repeated.status_code == 422
    assert repeated.json()["error"]["code"] == "duplicate_answer"

    out_of_range = [dict(item) for item in answers]
    out_of_range[0]["selected_index"] = 9
    assert client.post(
        f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": out_of_range}
    ).status_code == 422

    foreign_question = [
        answers[0],
        answers[1],
        {"question_id": "00000000-0000-0000-0000-000000000000", "selected_index": 0},
    ]
    unknown = client.post(
        f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": foreign_question}
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "unknown_question"
    assert db_session.execute(select(func.count()).select_from(QuizAttempt)).scalar_one() == 0


def test_quiz_is_scoped_to_the_owner(app):
    client_a = new_client(app)
    register_user(client_a, email="quiz-a@example.com")
    document = _ready_document(client_a)
    quiz = _create_quiz(client_a, document_ids=[document["id"]], question_count=3)

    client_b = new_client(app)
    register_user(client_b, email="quiz-b@example.com")
    assert client_b.get(f"/api/v1/quizzes/{quiz['id']}").status_code == 404
    assert client_b.delete(f"/api/v1/quizzes/{quiz['id']}").status_code == 404
    assert client_b.get("/api/v1/quizzes").json()["items"] == []
    foreign_attempt = client_b.post(
        f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": _answers_for(quiz)}
    )
    assert foreign_attempt.status_code == 404
    foreign_document = client_b.post(
        "/api/v1/quizzes", json={"document_ids": [document["id"]], "question_count": 3}
    )
    assert foreign_document.status_code == 404


def test_subject_quiz_uses_only_that_subject_and_keeps_the_link(client):
    register_user(client)
    subject = client.post("/api/v1/subjects", json={"name": "Operating systems"}).json()
    with_subject = _ready_document(client, filename="os.pdf", subject_id=subject["id"])
    _ready_document(client, filename="other.pdf")

    quiz = _create_quiz(client, subject_id=subject["id"], question_count=3)
    assert quiz["subject_id"] == subject["id"]
    assert quiz["document_ids"] == [with_subject["id"]]
    assert quiz["title"] == "Quiz: Operating systems"
    for question in quiz["questions"]:
        assert question["filename"] == "os.pdf"

    assert client.delete(f"/api/v1/subjects/{subject['id']}").status_code == 204
    after = client.get(f"/api/v1/quizzes/{quiz['id']}").json()
    assert after["subject_id"] is None
    assert after["questions"][0]["filename"] == "os.pdf"


def test_generation_fails_honestly_without_ready_or_enough_text(client):
    register_user(client)
    empty = client.post(
        "/api/v1/quizzes", json={"document_ids": [], "question_count": 3}
    )
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "no_ready_documents"

    tiny = upload_pdf(
        client,
        make_pdf(["Short page. Only one small sentence here."]),
        filename="tiny.pdf",
    ).json()
    too_small = client.post(
        "/api/v1/quizzes", json={"document_ids": [tiny["id"]], "question_count": 3}
    )
    assert too_small.status_code == 422
    assert too_small.json()["error"]["code"] == "not_enough_content"

    failing = upload_pdf(client, b"%PDF-1.4\nnot a real pdf\n", filename="broken.pdf").json()
    not_ready = client.post(
        "/api/v1/quizzes", json={"document_ids": [failing["id"]], "question_count": 3}
    )
    assert not_ready.status_code == 409
    assert not_ready.json()["error"]["code"] == "document_not_ready"


def test_deleting_a_quiz_removes_questions_and_attempts(client, db_session):
    register_user(client)
    document = _ready_document(client)
    quiz = _create_quiz(client, document_ids=[document["id"]], question_count=3)
    attempt = client.post(
        f"/api/v1/quizzes/{quiz['id']}/attempts", json={"answers": _answers_for(quiz)}
    )
    assert attempt.status_code == 201

    assert client.delete(f"/api/v1/quizzes/{quiz['id']}").status_code == 204
    assert client.get(f"/api/v1/quizzes/{quiz['id']}").status_code == 404
    for model in (Quiz, QuizQuestion, QuizAttempt, QuizAnswer):
        assert db_session.execute(select(func.count()).select_from(model)).scalar_one() == 0


def test_deleting_a_document_keeps_the_quiz_with_its_source_label(client):
    register_user(client)
    document = _ready_document(client)
    quiz = _create_quiz(client, document_ids=[document["id"]], question_count=3)
    assert client.delete(f"/api/v1/documents/{document['id']}").status_code == 204
    detail = client.get(f"/api/v1/quizzes/{quiz['id']}")
    assert detail.status_code == 200
    assert detail.json()["questions"][0]["filename"] == "os-notes.pdf"
    assert detail.json()["document_ids"] == [document["id"]]
