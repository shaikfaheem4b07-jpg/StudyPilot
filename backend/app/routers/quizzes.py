"""Extractive quizzes generated from ready documents, with saved attempts.

Questions never expose the answer key. The server scores each submitted
attempt; the response then shows the correct option, the source sentence and
its file and page.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import APIRouter
from sqlalchemy import select

from app.assessment.generator import generate_quiz
from app.audit import record_audit
from app.deps import CurrentAuth, DbSession, get_owned_or_404
from app.errors import AppError
from app.models import Quiz, QuizAnswer, QuizAttempt, QuizQuestion
from app.schemas import (
    QuizAnswerRequest,
    QuizAttemptOut,
    QuizAttemptRequest,
    QuizDetailOut,
    QuizGenerateRequest,
    QuizListOut,
    QuizOut,
    QuizQuestionOut,
    QuizResultOut,
    QuizStatsOut,
)

router = APIRouter(prefix="/quizzes", tags=["quizzes"])


@dataclass(frozen=True)
class _Stats:
    attempts: int = 0
    best_percent: int | None = None
    last_percent: int | None = None


def _percent(attempt: QuizAttempt) -> int:
    if attempt.score_total <= 0:
        return 0
    return round(attempt.score_correct * 100 / attempt.score_total)


def _stats_for(db, owner_id: uuid.UUID, quiz_ids: list[uuid.UUID]) -> dict[uuid.UUID, _Stats]:
    if not quiz_ids:
        return {}
    attempts = list(
        db.execute(
            select(QuizAttempt)
            .where(QuizAttempt.owner_id == owner_id, QuizAttempt.quiz_id.in_(quiz_ids))
            .order_by(QuizAttempt.created_at.desc(), QuizAttempt.id.desc())
        ).scalars()
    )
    grouped: dict[uuid.UUID, list[int]] = {}
    for attempt in attempts:  # newest first
        grouped.setdefault(attempt.quiz_id, []).append(_percent(attempt))
    return {
        quiz_id: _Stats(attempts=len(percents), best_percent=max(percents), last_percent=percents[0])
        for quiz_id, percents in grouped.items()
    }


def _quiz_out(quiz: Quiz, stats: _Stats) -> QuizOut:
    return QuizOut(
        id=quiz.id,
        title=quiz.title,
        mode=quiz.mode,
        subject_id=quiz.subject_id,
        document_ids=[uuid.UUID(str(item)) for item in (quiz.document_ids or [])],
        question_count=quiz.question_count,
        created_at=quiz.created_at,
        stats=QuizStatsOut(
            attempts=stats.attempts,
            best_percent=stats.best_percent,
            last_percent=stats.last_percent,
        ),
    )


def _questions(db, quiz_id: uuid.UUID) -> list[QuizQuestion]:
    return list(
        db.execute(
            select(QuizQuestion).where(QuizQuestion.quiz_id == quiz_id).order_by(QuizQuestion.ordinal)
        ).scalars()
    )


@router.post("", status_code=201, response_model=QuizDetailOut)
def create_quiz(payload: QuizGenerateRequest, auth: CurrentAuth, db: DbSession):
    generated = generate_quiz(
        db,
        owner_id=auth.user.id,
        document_ids=payload.document_ids,
        subject_id=payload.subject_id,
        count=payload.question_count,
        title=payload.title,
    )
    quiz = Quiz(
        owner_id=auth.user.id,
        subject_id=generated.subject_id,
        title=generated.title,
        mode="extractive",
        document_ids=[str(item) for item in generated.document_ids],
        question_count=len(generated.questions),
    )
    db.add(quiz)
    db.flush()
    questions: list[QuizQuestion] = []
    for ordinal, item in enumerate(generated.questions):
        question = QuizQuestion(
            quiz_id=quiz.id,
            ordinal=ordinal,
            prompt=item.prompt,
            options=item.options,
            correct_index=item.correct_index,
            explanation=item.explanation,
            document_id=item.document_id,
            filename=item.filename,
            page=item.page,
            snippet=item.snippet,
        )
        db.add(question)
        questions.append(question)
    record_audit(
        db,
        "quiz.create",
        actor_user_id=auth.user.id,
        entity_type="quiz",
        entity_id=quiz.id,
        meta={"question_count": len(questions), "mode": quiz.mode},
    )
    db.commit()
    return QuizDetailOut(
        **_quiz_out(quiz, _Stats()).model_dump(),
        questions=[
            QuizQuestionOut(
                id=question.id,
                ordinal=question.ordinal,
                prompt=question.prompt,
                options=list(question.options),
                filename=question.filename,
                page=question.page,
            )
            for question in questions
        ],
    )


@router.get("", response_model=QuizListOut)
def list_quizzes(auth: CurrentAuth, db: DbSession):
    quizzes = list(
        db.execute(
            select(Quiz)
            .where(Quiz.owner_id == auth.user.id)
            .order_by(Quiz.created_at.desc(), Quiz.id.desc())
        ).scalars()
    )
    stats = _stats_for(db, auth.user.id, [quiz.id for quiz in quizzes])
    return QuizListOut(
        items=[_quiz_out(quiz, stats.get(quiz.id, _Stats())) for quiz in quizzes],
        total=len(quizzes),
    )


@router.get("/{quiz_id}", response_model=QuizDetailOut)
def get_quiz(quiz_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    quiz = get_owned_or_404(db, Quiz, quiz_id, auth.user.id)
    questions = _questions(db, quiz.id)
    stats = _stats_for(db, auth.user.id, [quiz.id])
    return QuizDetailOut(
        **_quiz_out(quiz, stats.get(quiz.id, _Stats())).model_dump(),
        questions=[
            QuizQuestionOut(
                id=question.id,
                ordinal=question.ordinal,
                prompt=question.prompt,
                options=list(question.options),
                filename=question.filename,
                page=question.page,
            )
            for question in questions
        ],
    )


@router.delete("/{quiz_id}", status_code=204)
def delete_quiz(quiz_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    quiz = get_owned_or_404(db, Quiz, quiz_id, auth.user.id)
    record_audit(
        db,
        "quiz.delete",
        actor_user_id=auth.user.id,
        entity_type="quiz",
        entity_id=quiz.id,
    )
    db.delete(quiz)
    db.commit()
    return None


@router.post("/{quiz_id}/attempts", status_code=201, response_model=QuizAttemptOut)
def submit_attempt(
    quiz_id: uuid.UUID, payload: QuizAttemptRequest, auth: CurrentAuth, db: DbSession
):
    quiz = get_owned_or_404(db, Quiz, quiz_id, auth.user.id)
    questions = _questions(db, quiz.id)
    if not questions:
        raise AppError(409, "quiz_empty", "This quiz has no questions.")

    by_id = {question.id: question for question in questions}
    submitted: dict[uuid.UUID, QuizAnswerRequest] = {}
    for answer in payload.answers:
        question = by_id.get(answer.question_id)
        if question is None:
            raise AppError(422, "unknown_question", "The answer list contains a question from another quiz.")
        if answer.question_id in submitted:
            raise AppError(422, "duplicate_answer", "Each question can be answered only once.")
        if answer.selected_index >= len(question.options):
            raise AppError(422, "invalid_answer", "The selected option does not exist.")
        submitted[answer.question_id] = answer

    if len(submitted) != len(questions):
        raise AppError(
            422,
            "incomplete_answers",
            f"Answer all {len(questions)} questions before you submit.",
        )

    correct = 0
    results: list[QuizResultOut] = []
    answers: list[QuizAnswer] = []
    for question in questions:
        answer = submitted[question.id]
        is_correct = answer.selected_index == question.correct_index
        if is_correct:
            correct += 1
        answers.append(
            QuizAnswer(
                question_id=question.id,
                selected_index=answer.selected_index,
                is_correct=is_correct,
            )
        )
        results.append(
            QuizResultOut(
                question_id=question.id,
                ordinal=question.ordinal,
                prompt=question.prompt,
                options=list(question.options),
                selected_index=answer.selected_index,
                correct_index=question.correct_index,
                is_correct=is_correct,
                explanation=question.explanation,
                document_id=question.document_id,
                filename=question.filename,
                page=question.page,
                snippet=question.snippet,
            )
        )

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        owner_id=auth.user.id,
        score_correct=correct,
        score_total=len(questions),
    )
    db.add(attempt)
    db.flush()
    for answer in answers:
        answer.attempt_id = attempt.id
        db.add(answer)
    record_audit(
        db,
        "quiz.attempt",
        actor_user_id=auth.user.id,
        entity_type="quiz",
        entity_id=quiz.id,
        meta={"score_correct": correct, "score_total": len(questions)},
    )
    db.commit()
    return QuizAttemptOut(
        id=attempt.id,
        quiz_id=quiz.id,
        score_correct=correct,
        score_total=len(questions),
        percent=_percent(attempt),
        created_at=attempt.created_at,
        results=results,
    )
