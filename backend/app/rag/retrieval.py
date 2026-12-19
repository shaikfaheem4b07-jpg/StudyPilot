"""Hybrid retrieval over one or more embedding spaces.

- Chunks are grouped by their embedding space. The question is embedded once
  per space that appears in the selected documents; vectors from different
  spaces are never compared.
- Vector rankings (one per space) and the keyword ranking are merged with
  reciprocal rank fusion.
- pgvector cosine search is used on PostgreSQL when PGVECTOR_ENABLED=true;
  otherwise cosine runs in Python over stored vectors.
- Scope is always restricted by owner_id and by the selected document ids.
"""
from __future__ import annotations

import math
import uuid
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.service import AiRuntime, embed_for_space_query
from app.config import pgvector_enabled_from_env
from app.db import is_postgres
from app.models import (
    Document,
    DocumentChunk,
    DocumentPage,
    EmbeddingSpace,
    INDEXED_VECTOR_DIMS,
)
from app.rag.chunking import normalize_ws, split_sentences
from app.rag.embeddings import content_terms, cosine, embed_text
from app.rag.vector_store import vector_model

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


def _vector_ranking(
    db: Session,
    *,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    space: EmbeddingSpace,
    query_vector: list[float],
    limit: int,
) -> list[tuple[str, float]]:
    model = vector_model(space.dim)
    if model is None or len(query_vector) != space.dim:
        return []
    if uses_pgvector(db):
        distance = model.vector.cosine_distance(query_vector).label("distance")
        rows = db.execute(
            select(model.chunk_id, distance)
            .join(DocumentChunk, DocumentChunk.id == model.chunk_id)
            .where(
                DocumentChunk.owner_id == owner_id,
                DocumentChunk.document_id.in_(document_ids),
                DocumentChunk.embedding_space_id == space.id,
                model.space_id == space.id,
            )
            .order_by(distance)
            .limit(limit)
        ).all()
        return [(str(chunk_id), max(0.0, 1.0 - float(dist))) for chunk_id, dist in rows]

    rows = db.execute(
        select(model.chunk_id, model.vector)
        .join(DocumentChunk, DocumentChunk.id == model.chunk_id)
        .where(
            DocumentChunk.owner_id == owner_id,
            DocumentChunk.document_id.in_(document_ids),
            DocumentChunk.embedding_space_id == space.id,
            model.space_id == space.id,
        )
    ).all()
    scored = [(str(chunk_id), cosine(query_vector, vector)) for chunk_id, vector in rows]
    scored.sort(key=lambda item: item[1], reverse=True)
    return [(chunk_id, max(0.0, sim)) for chunk_id, sim in scored[:limit]]


def retrieve(
    db: Session,
    *,
    owner_id: uuid.UUID,
    document_ids: list[uuid.UUID],
    query: str,
    top_k: int = 6,
    runtime: AiRuntime | None = None,
) -> list[RetrievedChunk]:
    doc_ids = list(dict.fromkeys(document_ids))
    query_terms = content_terms(query)
    if not doc_ids or not query_terms:
        return []

    q_unique = set(query_terms)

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

    # Keyword ranking across all selected chunks.
    keyword: dict[str, tuple[float, float]] = {}
    for chunk in chunks:
        counts = Counter(content_terms(chunk.text))
        matched = q_unique & set(counts)
        if not matched:
            continue
        coverage = len(matched) / len(q_unique)
        score = sum(math.log1p(counts[t]) for t in matched) * (0.5 + coverage)
        keyword[str(chunk.id)] = (score, coverage)
    keyword_ranking = sorted(
        keyword.items(), key=lambda item: (-item[1][0], chunk_by_id[item[0]].chunk_index)
    )[:candidate_limit]

    rrf: dict[str, float] = {}
    vector_sims: dict[str, float] = {}
    for rank, (cid, _info) in enumerate(keyword_ranking, start=1):
        rrf[cid] = rrf.get(cid, 0.0) + 1.0 / (RRF_K + rank)

    # Vector ranking per embedding space present in the selected documents.
    space_ids = {chunk.embedding_space_id for chunk in chunks if chunk.embedding_space_id is not None}
    spaces = list(
        db.execute(select(EmbeddingSpace).where(EmbeddingSpace.id.in_(space_ids))).scalars()
    ) if space_ids else []
    for space in sorted(spaces, key=lambda s: (s.dim, str(s.id))):
        space_chunk_ids = {str(chunk.id) for chunk in chunks if chunk.embedding_space_id == space.id}
        if not space_chunk_ids:
            continue
        if space.provider == "local_lexical":
            query_vector: list[float] | None = embed_text(query)
        elif runtime is not None:
            query_vector = embed_for_space_query(runtime, db, owner_id=owner_id, space=space, query=query)
        else:
            query_vector = None
        if query_vector is None:
            continue
        ranking = _vector_ranking(
            db,
            owner_id=owner_id,
            document_ids=owned_doc_ids,
            space=space,
            query_vector=query_vector,
            limit=candidate_limit,
        )
        for rank, (cid, similarity) in enumerate(ranking, start=1):
            if cid not in space_chunk_ids:
                continue
            rrf[cid] = rrf.get(cid, 0.0) + 1.0 / (RRF_K + rank)
            vector_sims[cid] = similarity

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
        chunk = chunk_by_id.get(cid)
        if chunk is None:
            continue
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
