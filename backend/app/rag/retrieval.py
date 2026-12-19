"""Hybrid retrieval: local vector search + keyword matching, merged by RRF.

Scope is always restricted by owner_id and by the selected document ids.
pgvector HNSW/cosine search is used on PostgreSQL when PGVECTOR_ENABLED=true;
otherwise cosine similarity runs in Python over stored vectors.
"""
from __future__ import annotations

import math
import uuid
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import pgvector_enabled_from_env
from app.db import is_postgres
from app.models import ChunkVector, Document, DocumentChunk, DocumentPage
from app.rag.chunking import normalize_ws, split_sentences
from app.rag.embeddings import content_terms, cosine, embed_text

RRF_K = 60
MIN_COVERAGE = 0.34
MIN_VECTOR_SIMILARITY = 0.22


@dataclass
class RetrievedChunk:
    chunk: DocumentChunk
    filename: str
    page_text: str
    vector_similarity: float | None
    keyword_score: float
    coverage: float
    score: float


def is_relevant(coverage: float, vector_similarity: float | None) -> bool:
    if coverage >= MIN_COVERAGE:
        return True
    return vector_similarity is not None and vector_similarity >= MIN_VECTOR_SIMILARITY


def uses_pgvector(db: Session) -> bool:
    return is_postgres(db) and pgvector_enabled_from_env()


def snippet_for(text: str, query: str, max_chars: int = 280) -> str:
    """Best matching sentence from text, or a verbatim prefix. Never invented."""
    terms = set(content_terms(query))
    sentences = split_sentences(text)
    best = ""
    best_hits = 0
    for sentence in sentences:
        hits = len(terms & set(content_terms(sentence)))
        if hits > best_hits:
            best, best_hits = sentence, hits
    if not best:
        best = normalize_ws(text)
    if len(best) > max_chars:
        best = best[:max_chars].rsplit(" ", 1)[0] or best[:max_chars]
    return best


def _vector_similarities(
    db: Session,
    *,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    query: str,
    query_vector: list[float],
    limit: int,
) -> dict[str, float]:
    if uses_pgvector(db):
        distance = ChunkVector.vector.cosine_distance(query_vector).label("distance")
        rows = db.execute(
            select(ChunkVector.chunk_id, distance)
            .join(DocumentChunk, DocumentChunk.id == ChunkVector.chunk_id)
            .where(
                DocumentChunk.owner_id == owner_id,
                DocumentChunk.document_id.in_(document_ids),
            )
            .order_by(distance)
            .limit(limit)
        ).all()
        return {str(chunk_id): max(0.0, 1.0 - float(dist)) for chunk_id, dist in rows}

    rows = db.execute(
        select(ChunkVector.chunk_id, ChunkVector.vector)
        .join(DocumentChunk, DocumentChunk.id == ChunkVector.chunk_id)
        .where(
            DocumentChunk.owner_id == owner_id,
            DocumentChunk.document_id.in_(document_ids),
        )
    ).all()
    scored = [(str(chunk_id), cosine(query_vector, vector)) for chunk_id, vector in rows]
    scored.sort(key=lambda item: item[1], reverse=True)
    return {chunk_id: max(0.0, sim) for chunk_id, sim in scored[:limit]}


def retrieve(
    db: Session,
    *,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    query: str,
    top_k: int = 6,
) -> list[RetrievedChunk]:
    doc_ids = list(dict.fromkeys(document_ids))
    query_terms = content_terms(query)
    if not doc_ids or not query_terms:
        return []

    q_unique = set(query_terms)
    query_vector = embed_text(query)

    docs = {
        d.id: d.filename
        for d in db.execute(
            select(Document).where(Document.id.in_(doc_ids), Document.owner_id == owner_id)
        ).scalars()
    }
    owned_doc_ids = list(docs.keys())
    if not owned_doc_ids:
        return []

    chunks = list(
        db.execute(
            select(DocumentChunk).where(
                DocumentChunk.owner_id == owner_id,
                DocumentChunk.document_id.in_(owned_doc_ids),
            )
        ).scalars()
    )
    if not chunks:
        return []

    candidate_limit = max(top_k * 4, 20)
    chunk_by_id = {str(c.id): c for c in chunks}

    # Keyword ranking.
    keyword: dict[str, tuple[float, float]] = {}
    for chunk in chunks:
        counts = Counter(content_terms(chunk.text))
        matched = q_unique & set(counts)
        if not matched:
            continue
        coverage = len(matched) / len(q_unique)
        score = sum(math.log1p(counts[t]) for t in matched) * (0.5 + coverage)
        keyword[str(chunk.id)] = (score, coverage)
    keyword_ranking = sorted(keyword.items(), key=lambda item: (-item[1][0], chunk_by_id[item[0]].chunk_index))
    keyword_ranking = keyword_ranking[:candidate_limit]

    # Vector ranking.
    vector_sims = _vector_similarities(
        db,
        owner_id=owner_id,
        document_ids=owned_doc_ids,
        query=query,
        query_vector=query_vector,
        limit=candidate_limit,
    )
    vector_ranking = sorted(
        ((cid, sim) for cid, sim in vector_sims.items() if sim > 0.0 and cid in chunk_by_id),
        key=lambda item: item[1],
        reverse=True,
    )

    # Reciprocal rank fusion of the two rankings.
    rrf: dict[str, float] = {}
    for rank, (cid, _sim) in enumerate(vector_ranking, start=1):
        rrf[cid] = rrf.get(cid, 0.0) + 1.0 / (RRF_K + rank)
    for rank, (cid, _info) in enumerate(keyword_ranking, start=1):
        rrf[cid] = rrf.get(cid, 0.0) + 1.0 / (RRF_K + rank)

    page_texts = {
        (str(doc_id), page_number): text
        for doc_id, page_number, text in db.execute(
            select(DocumentPage.document_id, DocumentPage.page_number, DocumentPage.text).where(
                DocumentPage.document_id.in_(owned_doc_ids)
            )
        ).all()
    }

    results: list[RetrievedChunk] = []
    for cid, score in rrf.items():
        chunk = chunk_by_id[cid]
        kw_score, coverage = keyword.get(cid, (0.0, 0.0))
        vec_sim = vector_sims.get(cid)
        if not is_relevant(coverage, vec_sim):
            continue
        results.append(
            RetrievedChunk(
                chunk=chunk,
                filename=docs[chunk.document_id],
                page_text=page_texts.get((str(chunk.document_id), chunk.page_number), ""),
                vector_similarity=vec_sim,
                keyword_score=kw_score,
                coverage=coverage,
                score=score,
            )
        )
    results.sort(key=lambda r: (-r.score, -r.keyword_score, r.chunk.chunk_index))
    return results[:top_k]
