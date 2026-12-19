"""Per-dimension vector storage helpers.

Vectors live in dev-specific tables (chunk_vectors_384 ... chunk_vectors_3072)
so PostgreSQL + pgvector can declare typed columns and an HNSW index. On
SQLite and PostgreSQL without pgvector the same tables store JSON arrays and
cosine similarity runs in Python.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import VECTOR_DIMS, VECTOR_MODELS, EmbeddingSpace

SUPPORTED_EMBEDDING_DIMS = VECTOR_DIMS


def vector_model(dim: int):
    return VECTOR_MODELS.get(dim)


def get_or_create_space(
    db: Session,
    *,
    provider: str,
    model: str,
    dim: int,
    profile_id=None,
    semantic: bool = False,
) -> EmbeddingSpace:
    if dim not in VECTOR_MODELS:
        raise ValueError(f"Unsupported embedding dimension: {dim}")
    space = db.execute(
        select(EmbeddingSpace).where(
            EmbeddingSpace.provider == provider,
            EmbeddingSpace.model == model,
            EmbeddingSpace.dim == dim,
        )
    ).scalar_one_or_none()
    if space is None:
        space = EmbeddingSpace(
            provider=provider, model=model, dim=dim, semantic=semantic, profile_id=profile_id
        )
        db.add(space)
        db.flush()
    elif space.profile_id is None and profile_id is not None:
        space.profile_id = profile_id
    return space


def count_vectors(db: Session) -> int:
    total = 0
    for model in VECTOR_MODELS.values():
        total += db.execute(select(func.count()).select_from(model)).scalar_one()
    return total
