"""Exam predictor: topic frequency from uploaded past papers.

The predictor is deterministic and extractive. It counts the words that repeat
across the pages of the past papers you select, then reports where each word
appears. It never guesses what an exam will ask, and it never uses outside data.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assessment.generator import STOPWORDS, WORD_RE, select_ready_documents
from app.errors import AppError
from app.models import Document, DocumentPage
from app.rag.chunking import normalize_ws, split_sentences

MIN_WORD_LENGTH = 5
MAX_TOPICS = 20
MAX_EVIDENCE = 3
MAX_SNIPPET = 220
HIGH_CONFIDENCE_PAPERS = 3
MEDIUM_CONFIDENCE_PAPERS = 2

DISCLAIMER = (
    "This is a study hint built only from the past papers you selected. "
    "It shows which words come back often and where they appear. It cannot "
    "predict the real paper and it is not a guarantee."
)


@dataclass
class _Topic:
    key: str
    display: str
    papers: set[uuid.UUID] = field(default_factory=set)
    pages: set[tuple[uuid.UUID, int]] = field(default_factory=set)
    mentions: int = 0
    evidence: list[dict] = field(default_factory=list)


def _window(text: str, keyword: str) -> str:
    """A readable, verbatim window of the page text around the keyword."""
    flat = normalize_ws(text)
    index = flat.lower().find(keyword.lower())
    if index < 0:
        return flat[:MAX_SNIPPET]
    start = max(0, index - 80)
    end = min(len(flat), index + len(keyword) + 120)
    if start > 0:
        space = flat.find(" ", start)
        start = space + 1 if 0 <= space < index else start
    if end < len(flat):
        space = flat.rfind(" ", index, end)
        end = space if space > index else end
    snippet = flat[start:end].strip()
    if start > 0:
        snippet = f"... {snippet}"
    if end < len(flat):
        snippet = f"{snippet} ..."
    return snippet[:MAX_SNIPPET]


def _key(word: str) -> str:
    lowered = word.lower()
    if len(lowered) > 4 and lowered.endswith("s") and not lowered.endswith("ss"):
        return lowered[:-1]
    return lowered


def predict_topics(
    db: Session,
    *,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    limit: int = 8,
) -> dict:
    """Return ranked topics with evidence and a confidence label."""
    if not document_ids:
        raise AppError(
            422,
            "no_past_papers",
            "Choose at least one past paper. Upload a PDF and select it here.",
        )
    if not 1 <= limit <= MAX_TOPICS:
        raise AppError(422, "invalid_limit", f"Choose between 1 and {MAX_TOPICS} topics.")

    documents: list[Document] = select_ready_documents(db, owner_id, document_ids, None)
    filenames = {document.id: document.filename for document in documents}
    pages = db.execute(
        select(DocumentPage.document_id, DocumentPage.page_number, DocumentPage.text)
        .where(DocumentPage.document_id.in_([document.id for document in documents]))
        .order_by(DocumentPage.document_id, DocumentPage.page_number)
    ).all()

    topics: dict[str, _Topic] = {}
    for document_id, page_number, text in pages:
        seen_on_page: set[str] = set()
        for sentence in split_sentences(text):
            clean = normalize_ws(sentence)
            if not clean:
                continue
            for word in WORD_RE.findall(clean):
                key = _key(word)
                if len(key) < MIN_WORD_LENGTH or word.lower() in STOPWORDS:
                    continue
                topic = topics.get(key)
                if topic is None:
                    topic = _Topic(key=key, display=word.lower())
                    topics[key] = topic
                topic.mentions += 1
                seen_on_page.add(key)
                if len(topic.evidence) < MAX_EVIDENCE:
                    snippet = _window(text, word)
                    if not any(item["snippet"] == snippet for item in topic.evidence):
                        topic.evidence.append(
                            {
                                "document_id": str(document_id),
                                "filename": filenames.get(document_id, "document"),
                                "page": page_number,
                                "snippet": snippet,
                            }
                        )
        for key in seen_on_page:
            topic = topics[key]
            topic.papers.add(document_id)
            topic.pages.add((document_id, page_number))

    ranked = sorted(
        topics.values(),
        key=lambda item: (-len(item.papers), -len(item.pages), -item.mentions, item.key),
    )

    items = []
    for topic in ranked[:limit]:
        paper_count = len(topic.papers)
        page_count = len(topic.pages)
        if paper_count >= HIGH_CONFIDENCE_PAPERS and page_count >= HIGH_CONFIDENCE_PAPERS:
            confidence = "high"
        elif paper_count >= MEDIUM_CONFIDENCE_PAPERS or page_count >= MEDIUM_CONFIDENCE_PAPERS:
            confidence = "medium"
        else:
            confidence = "low"
        items.append(
            {
                "topic": topic.display.capitalize(),
                "paper_count": paper_count,
                "page_count": page_count,
                "mentions": topic.mentions,
                "confidence": confidence,
                "basis": (
                    f"Seen in {paper_count} of {len(documents)} past paper(s) "
                    f"and on {page_count} page(s)."
                ),
                "evidence": topic.evidence,
            }
        )

    flags: list[str] = []
    if len(documents) < MEDIUM_CONFIDENCE_PAPERS:
        flags.append("few_papers")
    if not items:
        flags.append("no_topics")

    return {
        "items": items,
        "paper_count": len(documents),
        "papers": [
            {"document_id": str(document.id), "filename": document.filename}
            for document in documents
        ],
        "flags": flags,
        "disclaimer": DISCLAIMER,
    }
