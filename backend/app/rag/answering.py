"""Extractive answer and summary generation (no AI provider configured).

Answers quote sentences that exist verbatim in the retrieved chunks. Refusals
happen before any generation when retrieval is empty or below the relevance
gate, and always carry a flag and no citations.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.service import AiRuntime
from app.models import Document, DocumentPage
from app.rag.chunking import normalize_ws, split_sentences
from app.rag.citations import validate_and_strip_citations
from app.rag.embeddings import content_terms
from app.rag.retrieval import RetrievedChunk, retrieve, snippet_for

PROVIDER = "local_extractive"
MODEL = "local-extractive-v1"
MODE = "extractive"

REFUSAL_NO_DOCUMENTS = (
    "I cannot answer yet because no documents are selected for this conversation. "
    "Add a document and ask me again."
)
REFUSAL_NO_EVIDENCE = (
    "I looked through your selected documents, but I could not find enough evidence to answer "
    "that question. Try other words, or check that the right documents are selected."
)
EXTRACTIVE_NOTE = (
    "Extractive mode: no AI provider is set up yet, so this answer uses exact sentences from "
    "your documents. I have not rewritten them."
)
EXTRACTIVE_INTRO = "Here is what your documents say about that:"
EXTRACTIVE_FOLLOW_UP = (
    "If you would like a natural answer in my own words, add an AI provider under AI providers."
)
SEARCH_NOTE = (
    "Lexical search (Phase 1): hashed word embeddings plus keyword matching. No AI provider is used."
)
SUMMARY_NOTE = EXTRACTIVE_NOTE + " This summary is extractive."

MAX_ANSWER_SENTENCES = 3
MAX_SUMMARY_SENTENCES = 12
MAX_SUMMARY_PER_PAGE = 2


@dataclass
class AnswerResult:
    content: str
    citations: list[dict] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    provider: str = PROVIDER
    model: str = MODEL
    mode: str = MODE


def build_query(question: str, previous_question: str | None = None) -> str:
    """Simple follow-up handling: a short question borrows context from the
    previous user question so pronouns like 'it' still match document terms."""
    if previous_question and len(content_terms(question)) < 3:
        return f"{previous_question} {question}".strip()
    return question


def _refusal(text: str, flag: str) -> AnswerResult:
    return AnswerResult(content=text, citations=[], flags=[flag])


def _pick_sentences(
    question: str, relevant: list[RetrievedChunk]
) -> list[tuple[RetrievedChunk, str]]:
    q_terms = set(content_terms(question))
    picked: list[tuple[RetrievedChunk, str]] = []
    seen: set[str] = set()
    for item in relevant[:4]:
        candidates: list[tuple[float, str]] = []
        for sentence in split_sentences(item.chunk.text):
            if len(sentence) < 15:
                continue
            matched = len(q_terms & set(content_terms(sentence)))
            if matched == 0:
                continue
            candidates.append((matched / max(1, len(q_terms)), sentence))
        candidates.sort(key=lambda pair: -pair[0])
        for _bonus, sentence in candidates:
            key = normalize_ws(sentence).lower()
            if key in seen:
                continue
            seen.add(key)
            picked.append((item, sentence))
            break
        if len(picked) >= MAX_ANSWER_SENTENCES:
            break
    if not picked and relevant:
        top = relevant[0]
        picked.append((top, snippet_for(top.chunk.text, question)))
    return picked


def generate_extractive_answer(
    db: Session,
    *,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    question: str,
    previous_question: str | None = None,
    runtime: AiRuntime | None = None,
) -> AnswerResult:
    if not document_ids:
        return _refusal(REFUSAL_NO_DOCUMENTS, "no_documents")

    query = build_query(question, previous_question)
    retrieved = retrieve(
        db, owner_id=owner_id, document_ids=document_ids, query=query, runtime=runtime
    )
    if not retrieved:
        return _refusal(REFUSAL_NO_EVIDENCE, "insufficient_evidence")

    picked = _pick_sentences(query, retrieved)
    if not picked:
        return _refusal(REFUSAL_NO_EVIDENCE, "insufficient_evidence")

    allowed: list[dict] = []
    page_texts: dict[tuple[str, int], str] = {}
    lines: list[str] = []
    for index, (item, sentence) in enumerate(picked, start=1):
        marker = f"[S{index}]"
        snippet = normalize_ws(sentence)
        allowed.append(
            {
                "marker": marker,
                "document_id": str(item.chunk.document_id),
                "filename": item.filename,
                "page": item.chunk.page_number,
                "chunk_id": str(item.chunk.id),
                "snippet": snippet,
            }
        )
        page_texts[(str(item.chunk.document_id), item.chunk.page_number)] = item.page_text
        lines.append(
            f'- "{snippet}" {marker} (source: {item.filename}, page {item.chunk.page_number})'
        )

    content = f"{EXTRACTIVE_INTRO}\n\n{chr(10).join(lines)}\n\n{EXTRACTIVE_FOLLOW_UP}"
    clean, used, flags = validate_and_strip_citations(content, allowed, page_texts)
    return AnswerResult(content=clean, citations=used, flags=flags)


def summarize_document(db: Session, document: Document) -> dict:
    """Extractive summary with page references. Sentences are verbatim."""
    pages = list(
        db.execute(
            select(DocumentPage)
            .where(DocumentPage.document_id == document.id)
            .order_by(DocumentPage.page_number)
        ).scalars()
    )
    sentences: list[dict] = []
    for page in pages:
        if len(sentences) >= MAX_SUMMARY_SENTENCES:
            break
        chosen = [s for s in split_sentences(page.text) if len(s) >= 30][:MAX_SUMMARY_PER_PAGE]
        if not chosen and page.text:
            text = normalize_ws(page.text)
            chosen = [text[:280].rsplit(" ", 1)[0] or text[:280]]
        for text in chosen:
            if len(sentences) >= MAX_SUMMARY_SENTENCES:
                break
            sentences.append({"text": normalize_ws(text), "page": page.page_number})
    for index, sentence in enumerate(sentences, start=1):
        sentence["marker"] = f"[S{index}]"
    return {
        "document_id": document.id,
        "filename": document.filename,
        "mode": MODE,
        "provider": PROVIDER,
        "model": MODEL,
        "sentences": sentences,
        "note": SUMMARY_NOTE,
    }
