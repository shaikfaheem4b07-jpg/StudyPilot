"""Search across the current user's ready documents."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Request
from sqlalchemy import select

from app.deps import CurrentAuth, DbSession, get_owned_or_404
from app.models import Document
from app.rag.answering import SEARCH_NOTE
from app.rag.retrieval import retrieve, snippet_for
from app.schemas import SearchHitOut, SearchResultsOut

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResultsOut)
def search(
    request: Request,
    auth: CurrentAuth,
    db: DbSession,
    q: str = Query(min_length=1, max_length=400),
    document_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
):
    if document_id is not None:
        document = get_owned_or_404(db, Document, document_id, auth.user.id)
        doc_ids = [document.id] if document.status == "ready" else []
    else:
        doc_ids = list(
            db.execute(
                select(Document.id).where(
                    Document.owner_id == auth.user.id, Document.status == "ready"
                )
            ).scalars()
        )

    results = retrieve(
        db,
        owner_id=auth.user.id,
        document_ids=doc_ids,
        query=q,
        top_k=limit,
        runtime=request.app.state.ai_runtime,
    )
    hits = [
        SearchHitOut(
            document_id=item.chunk.document_id,
            filename=item.filename,
            page=item.chunk.page_number,
            chunk_id=item.chunk.id,
            snippet=snippet_for(item.chunk.text, q),
            vector_score=round(item.vector_similarity, 4) if item.vector_similarity is not None else None,
            keyword_score=round(item.keyword_score, 4),
            coverage=round(item.coverage, 4),
            score=round(item.score, 6),
        )
        for item in results
    ]
    return SearchResultsOut(
        query=q, mode="lexical", note=SEARCH_NOTE, hits=hits, total=len(hits)
    )
