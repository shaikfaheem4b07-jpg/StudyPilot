"""Turn ready document pages into fill-the-blank multiple choice questions.

The generator is deterministic for the same owner, documents and count, and it
never invents content: the prompt, the correct option and the explanation all
come from one verbatim sentence on one page.
"""
from __future__ import annotations

import random
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import get_owned_or_404, require_ready_document
from app.errors import AppError
from app.models import Document, DocumentPage, Subject
from app.rag.chunking import normalize_ws, split_sentences

MIN_QUESTIONS = 3
MAX_QUESTIONS = 20
OPTION_COUNT = 4
MIN_SENTENCE_WORDS = 7
MAX_SENTENCE_WORDS = 45

STOPWORDS = {
    "about", "above", "after", "again", "against", "almost", "along", "also", "although",
    "among", "another", "around", "because", "before", "being", "below", "between", "both",
    "cannot", "could", "during", "each", "either", "every", "first", "from", "further",
    "have", "having", "here", "into", "itself", "just", "least", "less", "like", "long",
    "made", "make", "many", "might", "more", "most", "much", "must", "near", "need",
    "never", "next", "only", "other", "over", "same", "should", "since", "some", "such",
    "than", "that", "their", "them", "then", "there", "these", "they", "this", "those",
    "through", "under", "until", "upon", "used", "uses", "using", "very", "were", "what",
    "when", "where", "which", "while", "will", "with", "within", "without", "would",
    "your", "yours", "called", "known", "often", "usually", "generally", "example",
    "including", "include", "includes", "allows", "allow", "makes", "give", "gives",
    "given", "takes", "take", "taken", "comes", "come", "goes", "went", "does", "doing",
    "done", "between", "three", "four", "five", "number", "different", "certain",
}

WORD_RE = re.compile(r"[A-Za-z][A-Za-z-]{4,}")


@dataclass(frozen=True)
class GeneratedQuestion:
    prompt: str
    options: list[str]
    correct_index: int
    explanation: str
    document_id: uuid.UUID
    filename: str
    page: int
    snippet: str


@dataclass(frozen=True)
class GeneratedQuiz:
    title: str
    subject_id: uuid.UUID | None
    document_ids: list[uuid.UUID]
    questions: list[GeneratedQuestion]


@dataclass(frozen=True)
class Candidate:
    document_id: uuid.UUID
    filename: str
    page: int
    sentence: str
    keywords: list[str]


def _keywords(text: str) -> list[str]:
    return [word for word in WORD_RE.findall(text) if word.lower() not in STOPWORDS]


def select_ready_documents(
    db: Session,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    subject_id: uuid.UUID | None,
) -> list[Document]:
    if subject_id is not None:
        get_owned_or_404(db, Subject, subject_id, owner_id)

    if document_ids:
        ordered: list[Document] = []
        seen: set[uuid.UUID] = set()
        for document_id in document_ids:
            if document_id in seen:
                continue
            seen.add(document_id)
            document = get_owned_or_404(db, Document, document_id, owner_id)
            require_ready_document(db, document.id, owner_id)
            ordered.append(document)
        return ordered

    stmt = select(Document).where(Document.owner_id == owner_id, Document.status == "ready")
    if subject_id is not None:
        stmt = stmt.where(Document.subject_id == subject_id)
    documents = list(
        db.execute(stmt.order_by(Document.created_at, Document.id)).scalars()
    )
    if not documents:
        raise AppError(
            422,
            "no_ready_documents",
            "No ready documents match this quiz. Upload a text PDF first.",
        )
    return documents


def collect_candidates(db: Session, documents: list[Document]) -> list[Candidate]:
    document_ids = [document.id for document in documents]
    filenames = {document.id: document.filename for document in documents}
    pages = db.execute(
        select(DocumentPage.document_id, DocumentPage.page_number, DocumentPage.text)
        .where(DocumentPage.document_id.in_(document_ids))
        .order_by(DocumentPage.document_id, DocumentPage.page_number)
    ).all()

    found: list[Candidate] = []
    seen: set[str] = set()
    for document_id, page_number, text in pages:
        for raw in split_sentences(text):
            sentence = normalize_ws(raw)
            key = sentence.lower()
            if key in seen:
                continue
            word_count = len(sentence.split())
            if not (MIN_SENTENCE_WORDS <= word_count <= MAX_SENTENCE_WORDS):
                continue
            if len(sentence) < 55 or len(sentence) > 420:
                continue
            keywords = _keywords(sentence)
            if not keywords:
                continue
            seen.add(key)
            found.append(
                Candidate(
                    document_id=document_id,
                    filename=filenames.get(document_id, "document"),
                    page=page_number,
                    sentence=sentence,
                    keywords=keywords,
                )
            )
    return found


def _blank_sentence(sentence: str, word: str) -> str | None:
    pattern = re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE)
    blanked, replaced = pattern.subn("____", sentence, count=1)
    return blanked if replaced == 1 else None


def _build_question(
    candidate: Candidate,
    pool: list[tuple[str, str]],
    rng: random.Random,
) -> GeneratedQuestion | None:
    # Prefer the longest keyword: it is usually the topic term, not a helper word.
    word = sorted(candidate.keywords, key=lambda item: (-len(item), item.lower()))[0]
    blanked = _blank_sentence(candidate.sentence, word)
    if blanked is None or "____" not in blanked:
        return None

    correct = word
    correct_key = word.lower()
    distractors: list[str] = []
    seen = {correct_key}
    for display, lowered in pool:
        if lowered in seen:
            continue
        seen.add(lowered)
        distractors.append(display)
        if len(distractors) == OPTION_COUNT - 1:
            break
    if len(distractors) < OPTION_COUNT - 1:
        return None

    options = [correct, *distractors]
    rng.shuffle(options)
    return GeneratedQuestion(
        prompt=f'Fill in the blank: "{blanked}"',
        options=options,
        correct_index=options.index(correct),
        explanation=f'The source sentence is: "{candidate.sentence}"',
        document_id=candidate.document_id,
        filename=candidate.filename,
        page=candidate.page,
        snippet=candidate.sentence,
    )


def generate_quiz(
    db: Session,
    *,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    subject_id: uuid.UUID | None,
    count: int,
    title: str | None = None,
) -> GeneratedQuiz:
    if not MIN_QUESTIONS <= count <= MAX_QUESTIONS:
        raise AppError(
            422,
            "invalid_question_count",
            f"Choose between {MIN_QUESTIONS} and {MAX_QUESTIONS} questions.",
        )

    documents = select_ready_documents(db, owner_id, document_ids, subject_id)
    candidates = collect_candidates(db, documents)
    if len(candidates) < MIN_QUESTIONS:
        raise AppError(
            422,
            "not_enough_content",
            "The selected documents do not contain enough text to build a quiz. Upload longer text PDFs.",
        )

    # Stable seed: the same request gives the same quiz and option order.
    seed = f"{owner_id}:{','.join(sorted(str(doc.id) for doc in documents))}:{count}"
    rng = random.Random(seed)
    shuffled = list(candidates)
    rng.shuffle(shuffled)

    # A distractor pool from every candidate sentence, not just the chosen ones.
    pool: list[tuple[str, str]] = []
    seen_words: set[str] = set()
    for candidate in candidates:
        for word in candidate.keywords:
            lowered = word.lower()
            if lowered in seen_words:
                continue
            seen_words.add(lowered)
            pool.append((word, lowered))

    questions: list[GeneratedQuestion] = []
    for candidate in shuffled:
        if len(questions) >= count:
            break
        question = _build_question(candidate, pool, rng)
        if question is not None:
            questions.append(question)

    if len(questions) < MIN_QUESTIONS:
        raise AppError(
            422,
            "not_enough_content",
            "The selected documents do not contain enough varied text to build a quiz.",
        )

    subject = None
    if subject_id is not None:
        subject = db.execute(select(Subject).where(Subject.id == subject_id)).scalar_one_or_none()

    if title:
        quiz_title = title
    elif subject is not None:
        quiz_title = f"Quiz: {subject.name}"
    else:
        base = documents[0].filename
        if base.lower().endswith(".pdf"):
            base = base[:-4]
        quiz_title = f"Quiz: {base}"[:200]

    return GeneratedQuiz(
        title=quiz_title,
        subject_id=subject_id,
        document_ids=[document.id for document in documents],
        questions=questions,
    )
