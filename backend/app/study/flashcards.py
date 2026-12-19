"""Build flashcard decks from verbatim document sentences.

A card asks the learner to supply one missing word. The answer and the full
source sentence stay on the card with the file and page, so the learner can
check every card against the document.
"""
from __future__ import annotations

import random
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assessment.generator import collect_candidates, select_ready_documents
from app.errors import AppError
from app.models import Subject

MIN_CARDS = 5
MAX_CARDS = 50
_DEFAULT_CARD_COUNT = 10


@dataclass(frozen=True)
class GeneratedCard:
    front: str
    back: str
    document_id: uuid.UUID
    filename: str
    page: int
    snippet: str


@dataclass(frozen=True)
class GeneratedDeck:
    title: str
    subject_id: uuid.UUID | None
    document_ids: list[uuid.UUID]
    cards: list[GeneratedCard]


def _blanked(sentence: str, word: str) -> str | None:
    pattern = re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE)
    blanked, replaced = pattern.subn("____", sentence, count=1)
    return blanked if replaced == 1 else None


def generate_deck(
    db: Session,
    *,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    subject_id: uuid.UUID | None,
    count: int = _DEFAULT_CARD_COUNT,
    title: str | None = None,
) -> GeneratedDeck:
    if not MIN_CARDS <= count <= MAX_CARDS:
        raise AppError(
            422,
            "invalid_card_count",
            f"Choose between {MIN_CARDS} and {MAX_CARDS} cards.",
        )

    documents = select_ready_documents(db, owner_id, document_ids, subject_id)
    candidates = collect_candidates(db, documents)
    if len(candidates) < MIN_CARDS:
        raise AppError(
            422,
            "not_enough_content",
            "The selected documents do not contain enough text to build flashcards. Upload longer text PDFs.",
        )

    seed = f"cards:{owner_id}:{','.join(sorted(str(doc.id) for doc in documents))}:{count}"
    rng = random.Random(seed)
    shuffled = list(candidates)
    rng.shuffle(shuffled)

    cards: list[GeneratedCard] = []
    seen_fronts: set[str] = set()
    for candidate in shuffled:
        if len(cards) >= count:
            break
        word = sorted(candidate.keywords, key=lambda item: (-len(item), item.lower()))[0]
        front = _blanked(candidate.sentence, word)
        if front is None or front.lower() in seen_fronts:
            continue
        seen_fronts.add(front.lower())
        cards.append(
            GeneratedCard(
                front=f'Fill in the blank: "{front}"',
                back=word,
                document_id=candidate.document_id,
                filename=candidate.filename,
                page=candidate.page,
                snippet=candidate.sentence,
            )
        )

    if len(cards) < MIN_CARDS:
        raise AppError(
            422,
            "not_enough_content",
            "The selected documents do not contain enough varied text to build flashcards.",
        )

    if title:
        deck_title = title
    elif subject_id is not None:
        subject = db.execute(select(Subject).where(Subject.id == subject_id)).scalar_one_or_none()
        deck_title = f"Deck: {subject.name}" if subject is not None else "Deck: subject"
    else:
        base = documents[0].filename
        if base.lower().endswith(".pdf"):
            base = base[:-4]
        deck_title = f"Deck: {base}"[:200]

    return GeneratedDeck(
        title=deck_title,
        subject_id=subject_id,
        document_ids=[document.id for document in documents],
        cards=cards,
    )
