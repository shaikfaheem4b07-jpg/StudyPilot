"""Mastery per subject, built from quiz answers and flashcard reviews.

Mastery is the share of correct quiz answers and successful reviews
(rating 3 or more). This is a simple, explainable score, not a prediction.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import APIRouter
from sqlalchemy import select

from app.db import utcnow
from app.deps import CurrentAuth, DbSession
from app.models import (
    Flashcard,
    FlashcardDeck,
    FlashcardReview,
    Quiz,
    QuizAttempt,
    Subject,
)
from app.schemas import MasteryItemOut, MasteryOut

router = APIRouter(prefix="/mastery", tags=["mastery"])

WEAK_THRESHOLD = 60
NO_SUBJECT_NAME = "No subject"


@dataclass
class _Bucket:
    subject_id: uuid.UUID | None
    subject_name: str
    quiz_attempts: int = 0
    quiz_correct: int = 0
    quiz_total: int = 0
    reviews: int = 0
    review_successes: int = 0
    review_lapses: int = 0
    cards_total: int = 0
    cards_due: int = 0

    @property
    def mastery_percent(self) -> int | None:
        units = self.quiz_total + self.reviews
        if units <= 0:
            return None
        return round((self.quiz_correct + self.review_successes) * 100 / units)


@router.get("", response_model=MasteryOut)
def mastery(auth: CurrentAuth, db: DbSession):
    buckets: dict[uuid.UUID | None, _Bucket] = {}

    def bucket(subject_id: uuid.UUID | None, name: str | None = None) -> _Bucket:
        if subject_id not in buckets:
            buckets[subject_id] = _Bucket(
                subject_id=subject_id,
                subject_name=name or NO_SUBJECT_NAME,
            )
        elif name:
            buckets[subject_id].subject_name = name
        return buckets[subject_id]

    for subject in db.execute(
        select(Subject).where(Subject.owner_id == auth.user.id)
    ).scalars():
        bucket(subject.id, subject.name)

    quiz_rows = db.execute(
        select(Quiz.subject_id, QuizAttempt.score_correct, QuizAttempt.score_total)
        .join(QuizAttempt, QuizAttempt.quiz_id == Quiz.id)
        .where(QuizAttempt.owner_id == auth.user.id)
    ).all()
    for subject_id, correct, total in quiz_rows:
        item = bucket(subject_id)
        item.quiz_attempts += 1
        item.quiz_correct += int(correct)
        item.quiz_total += int(total)

    review_rows = db.execute(
        select(FlashcardDeck.subject_id, FlashcardReview.rating)
        .join(Flashcard, Flashcard.id == FlashcardReview.card_id)
        .join(FlashcardDeck, FlashcardDeck.id == Flashcard.deck_id)
        .where(FlashcardReview.owner_id == auth.user.id)
    ).all()
    for subject_id, rating in review_rows:
        item = bucket(subject_id)
        item.reviews += 1
        if rating >= 3:
            item.review_successes += 1
        else:
            item.review_lapses += 1

    now = utcnow()
    card_rows = db.execute(
        select(FlashcardDeck.subject_id, Flashcard.due_at)
        .join(Flashcard, Flashcard.deck_id == FlashcardDeck.id)
        .where(Flashcard.owner_id == auth.user.id)
    ).all()
    for subject_id, due_at in card_rows:
        item = bucket(subject_id)
        item.cards_total += 1
        if due_at <= now:
            item.cards_due += 1

    items = [item for item in buckets.values() if item.quiz_total or item.reviews or item.cards_total]
    items.sort(
        key=lambda item: (
            item.mastery_percent is None,
            item.mastery_percent if item.mastery_percent is not None else 101,
            item.subject_name.lower(),
        )
    )

    return MasteryOut(
        items=[
            MasteryItemOut(
                subject_id=item.subject_id,
                subject_name=item.subject_name,
                quiz_attempts=item.quiz_attempts,
                quiz_correct=item.quiz_correct,
                quiz_total=item.quiz_total,
                quiz_percent=(
                    round(item.quiz_correct * 100 / item.quiz_total)
                    if item.quiz_total
                    else None
                ),
                reviews=item.reviews,
                review_successes=item.review_successes,
                review_lapses=item.review_lapses,
                cards_total=item.cards_total,
                cards_due=item.cards_due,
                mastery_percent=item.mastery_percent,
            )
            for item in items
        ],
        threshold=WEAK_THRESHOLD,
    )
