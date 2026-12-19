"""Flashcard decks, manual cards, the due queue and SM-2 reviews.

All cards belong to the signed-in user. Every review is stored and every card
keeps its own SM-2 state (ease, interval, repetitions, lapses, due date).
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Query
from sqlalchemy import delete, func, select

from app.audit import record_audit
from app.db import utcnow
from app.deps import CurrentAuth, DbSession, get_owned_or_404
from app.errors import not_found
from app.models import Flashcard, FlashcardDeck, FlashcardReview
from app.schemas import (
    CardCreateRequest,
    CardReviewOut,
    DeckDetailOut,
    DeckGenerateRequest,
    DeckListOut,
    DeckOut,
    FlashcardOut,
    QueueCardOut,
    ReviewHistoryOut,
    ReviewOut,
    ReviewQueueOut,
    ReviewRequest,
)
from app.study.flashcards import generate_deck
from app.study.sm2 import Sm2State, schedule

router = APIRouter(prefix="/flashcards", tags=["flashcards"])

DEFAULT_QUEUE_LIMIT = 20


def _card_out(card: Flashcard) -> FlashcardOut:
    return FlashcardOut(
        id=card.id,
        front=card.front,
        back=card.back,
        document_id=card.document_id,
        filename=card.filename,
        page=card.page,
        snippet=card.snippet,
        ease_factor=round(float(card.ease_factor), 4),
        interval_days=card.interval_days,
        repetitions=card.repetitions,
        lapses=card.lapses,
        due_at=card.due_at,
        last_reviewed_at=card.last_reviewed_at,
    )


def _deck_counts(db, deck_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    if not deck_ids:
        return {}
    now = utcnow()
    totals = dict(
        db.execute(
            select(Flashcard.deck_id, func.count())
            .where(Flashcard.deck_id.in_(deck_ids))
            .group_by(Flashcard.deck_id)
        ).all()
    )
    due = dict(
        db.execute(
            select(Flashcard.deck_id, func.count())
            .where(Flashcard.deck_id.in_(deck_ids), Flashcard.due_at <= now)
            .group_by(Flashcard.deck_id)
        ).all()
    )
    return {deck_id: (int(totals.get(deck_id, 0)), int(due.get(deck_id, 0))) for deck_id in deck_ids}


def _deck_out(deck: FlashcardDeck, counts: tuple[int, int]) -> DeckOut:
    total, due = counts
    return DeckOut(
        id=deck.id,
        title=deck.title,
        subject_id=deck.subject_id,
        document_ids=[uuid.UUID(str(item)) for item in (deck.document_ids or [])],
        created_at=deck.created_at,
        cards_total=total,
        due_count=due,
    )


def _review_out(review: FlashcardReview, card: Flashcard, deck: FlashcardDeck) -> ReviewOut:
    return ReviewOut(
        id=review.id,
        card_id=card.id,
        deck_id=deck.id,
        deck_title=deck.title,
        front=card.front,
        rating=review.rating,
        reviewed_at=review.reviewed_at,
        interval_days=review.interval_days,
        ease_factor=round(float(review.ease_factor), 4),
        due_at=review.due_at,
    )


def _deck_for_card(db, card: Flashcard, owner_id: uuid.UUID) -> FlashcardDeck:
    return get_owned_or_404(db, FlashcardDeck, card.deck_id, owner_id)


@router.post("/decks", status_code=201, response_model=DeckDetailOut)
def create_deck(payload: DeckGenerateRequest, auth: CurrentAuth, db: DbSession):
    generated = generate_deck(
        db,
        owner_id=auth.user.id,
        document_ids=payload.document_ids,
        subject_id=payload.subject_id,
        count=payload.card_count,
        title=payload.title,
    )
    deck = FlashcardDeck(
        owner_id=auth.user.id,
        subject_id=generated.subject_id,
        title=generated.title,
        document_ids=[str(item) for item in generated.document_ids],
        card_count=len(generated.cards),
    )
    db.add(deck)
    db.flush()
    now = utcnow()
    cards: list[Flashcard] = []
    for item in generated.cards:
        card = Flashcard(
            deck_id=deck.id,
            owner_id=auth.user.id,
            front=item.front,
            back=item.back,
            document_id=item.document_id,
            filename=item.filename,
            page=item.page,
            snippet=item.snippet,
            due_at=now,
        )
        db.add(card)
        cards.append(card)
    record_audit(
        db,
        "flashcard_deck.create",
        actor_user_id=auth.user.id,
        entity_type="flashcard_deck",
        entity_id=deck.id,
        meta={"cards": len(cards)},
    )
    db.commit()
    return DeckDetailOut(
        **_deck_out(deck, (len(cards), len(cards))).model_dump(),
        cards=[_card_out(card) for card in cards],
    )


@router.get("/decks", response_model=DeckListOut)
def list_decks(auth: CurrentAuth, db: DbSession):
    decks = list(
        db.execute(
            select(FlashcardDeck)
            .where(FlashcardDeck.owner_id == auth.user.id)
            .order_by(FlashcardDeck.created_at.desc(), FlashcardDeck.id.desc())
        ).scalars()
    )
    counts = _deck_counts(db, [deck.id for deck in decks])
    return DeckListOut(
        items=[_deck_out(deck, counts.get(deck.id, (0, 0))) for deck in decks],
        total=len(decks),
    )


@router.get("/decks/{deck_id}", response_model=DeckDetailOut)
def get_deck(deck_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    deck = get_owned_or_404(db, FlashcardDeck, deck_id, auth.user.id)
    cards = list(
        db.execute(
            select(Flashcard)
            .where(Flashcard.deck_id == deck.id, Flashcard.owner_id == auth.user.id)
            .order_by(Flashcard.created_at, Flashcard.id)
        ).scalars()
    )
    now = utcnow()
    due = sum(1 for card in cards if card.due_at <= now)
    return DeckDetailOut(
        **_deck_out(deck, (len(cards), due)).model_dump(),
        cards=[_card_out(card) for card in cards],
    )


@router.delete("/decks/{deck_id}", status_code=204)
def delete_deck(deck_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    deck = get_owned_or_404(db, FlashcardDeck, deck_id, auth.user.id)
    record_audit(
        db,
        "flashcard_deck.delete",
        actor_user_id=auth.user.id,
        entity_type="flashcard_deck",
        entity_id=deck.id,
    )
    db.delete(deck)
    db.commit()
    return None


@router.post("/decks/{deck_id}/cards", status_code=201, response_model=FlashcardOut)
def add_card(deck_id: uuid.UUID, payload: CardCreateRequest, auth: CurrentAuth, db: DbSession):
    deck = get_owned_or_404(db, FlashcardDeck, deck_id, auth.user.id)
    card = Flashcard(
        deck_id=deck.id,
        owner_id=auth.user.id,
        front=payload.front,
        back=payload.back,
        due_at=utcnow(),
    )
    db.add(card)
    record_audit(
        db,
        "flashcard.create",
        actor_user_id=auth.user.id,
        entity_type="flashcard",
        entity_id=card.id,
    )
    db.commit()
    return _card_out(card)


@router.delete("/decks/{deck_id}/cards/{card_id}", status_code=204)
def delete_card(deck_id: uuid.UUID, card_id: uuid.UUID, auth: CurrentAuth, db: DbSession):
    deck = get_owned_or_404(db, FlashcardDeck, deck_id, auth.user.id)
    card = db.execute(
        select(Flashcard).where(Flashcard.id == card_id, Flashcard.deck_id == deck.id)
    ).scalar_one_or_none()
    if card is None or card.owner_id != auth.user.id:
        raise not_found()
    record_audit(
        db,
        "flashcard.delete",
        actor_user_id=auth.user.id,
        entity_type="flashcard",
        entity_id=card.id,
    )
    db.execute(delete(FlashcardReview).where(FlashcardReview.card_id == card.id))
    db.delete(card)
    db.commit()
    return None


@router.get("/queue", response_model=ReviewQueueOut)
def review_queue(
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=DEFAULT_QUEUE_LIMIT, ge=1, le=100),
):
    now = utcnow()
    rows = db.execute(
        select(Flashcard, FlashcardDeck.title)
        .join(FlashcardDeck, FlashcardDeck.id == Flashcard.deck_id)
        .where(Flashcard.owner_id == auth.user.id, Flashcard.due_at <= now)
        .order_by(Flashcard.due_at, Flashcard.id)
        .limit(limit)
    ).all()
    items = [
        QueueCardOut(
            **_card_out(card).model_dump(),
            deck_id=card.deck_id,
            deck_title=title,
        )
        for card, title in rows
    ]
    total = db.execute(
        select(func.count())
        .select_from(Flashcard)
        .where(Flashcard.owner_id == auth.user.id, Flashcard.due_at <= now)
    ).scalar_one()
    return ReviewQueueOut(items=items, total=int(total))


@router.post("/cards/{card_id}/reviews", status_code=201, response_model=CardReviewOut)
def submit_review(
    card_id: uuid.UUID, payload: ReviewRequest, auth: CurrentAuth, db: DbSession
):
    card = get_owned_or_404(db, Flashcard, card_id, auth.user.id)
    deck = _deck_for_card(db, card, auth.user.id)
    result = schedule(
        Sm2State(
            ease=float(card.ease_factor),
            interval_days=card.interval_days,
            repetitions=card.repetitions,
        ),
        payload.quality,
    )
    now = utcnow()
    card.ease_factor = result.ease
    card.interval_days = result.interval_days
    card.repetitions = result.repetitions
    card.due_at = now + timedelta(days=result.interval_days)
    card.last_reviewed_at = now
    if result.lapsed:
        card.lapses += 1
    review = FlashcardReview(
        card_id=card.id,
        owner_id=auth.user.id,
        rating=payload.quality,
        interval_days=result.interval_days,
        ease_factor=result.ease,
        due_at=card.due_at,
        reviewed_at=now,
    )
    db.add(review)
    record_audit(
        db,
        "flashcard.review",
        actor_user_id=auth.user.id,
        entity_type="flashcard",
        entity_id=card.id,
        meta={"rating": payload.quality, "interval_days": result.interval_days},
    )
    db.commit()
    return CardReviewOut(card=_card_out(card), review=_review_out(review, card, deck))


@router.get("/history", response_model=ReviewHistoryOut)
def review_history(
    auth: CurrentAuth,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
):
    rows = db.execute(
        select(FlashcardReview, Flashcard, FlashcardDeck)
        .join(Flashcard, Flashcard.id == FlashcardReview.card_id)
        .join(FlashcardDeck, FlashcardDeck.id == Flashcard.deck_id)
        .where(FlashcardReview.owner_id == auth.user.id)
        .order_by(FlashcardReview.reviewed_at.desc(), FlashcardReview.id.desc())
        .limit(limit)
    ).all()
    items = [_review_out(review, card, deck) for review, card, deck in rows]
    total = db.execute(
        select(func.count())
        .select_from(FlashcardReview)
        .where(FlashcardReview.owner_id == auth.user.id)
    ).scalar_one()
    return ReviewHistoryOut(items=items, total=int(total))
