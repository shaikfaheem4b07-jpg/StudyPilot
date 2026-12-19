"""Local lexical embedder (Phase 1).

This is a hashed bag-of-words embedder: deterministic, offline, no API key.
It is lexical, NOT semantic: it matches shared words and word bigrams, not
meaning. `semantic=False` records that fact in embedding_spaces.
"""
from __future__ import annotations

import hashlib
import math
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EMBEDDING_DIM, EmbeddingSpace

PROVIDER = "local_lexical"
MODEL = "local-lexical-hash-v1"
DIM = EMBEDDING_DIM
SEMANTIC = False

STOPWORDS = frozenset(
    """
    a an and are as at be been being but by can could did do does doing for from had has have
    having he her here him his how i if in into is it its of on or our out over she should so
    some than that the their them then there these they this those to too under up was we were
    what when where which while who whom why will with would you your yours
    """.split()
)

_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def content_terms(text: str) -> list[str]:
    """Tokens with stopwords and single non-digit characters removed."""
    return [t for t in tokenize(text) if t not in STOPWORDS and (len(t) > 1 or t.isdigit())]


def embed_text(text: str, dim: int = DIM) -> list[float]:
    terms = content_terms(text)
    weights: dict[str, float] = {}
    for term in terms:
        weights[term] = weights.get(term, 0.0) + 1.0
    for first, second in zip(terms, terms[1:]):
        key = f"{first} {second}"
        weights[key] = weights.get(key, 0.0) + 0.5

    vec = [0.0] * dim
    for term, count in weights.items():
        weight = 1.0 + math.log(count) if count >= 1.0 else count
        digest = hashlib.blake2b(term.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        index = value % dim
        sign = 1.0 if ((value >> 63) & 1) == 0 else -1.0
        vec[index] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def get_or_create_space(db: Session) -> EmbeddingSpace:
    space = db.execute(
        select(EmbeddingSpace).where(
            EmbeddingSpace.provider == PROVIDER,
            EmbeddingSpace.model == MODEL,
            EmbeddingSpace.dim == DIM,
        )
    ).scalar_one_or_none()
    if space is None:
        space = EmbeddingSpace(provider=PROVIDER, model=MODEL, dim=DIM, semantic=SEMANTIC)
        db.add(space)
        db.flush()
    return space
