"""Unit tests for chunking, the local lexical embedder and query building."""
from __future__ import annotations

import math

from app.rag.chunking import (
    MAX_CHUNK_CHARS,
    TARGET_CHARS,
    PageText,
    chunk_document,
    chunk_page_text,
    normalize_text,
    split_sentences,
)
from app.rag.embeddings import DIM, MODEL, PROVIDER, SEMANTIC, content_terms, cosine, embed_text, tokenize
from app.rag.answering import build_query


def test_normalize_text_and_sentence_split_keep_text_verbatim():
    raw = "  First sentence. Second sentence!\r\n\r\n\r\nThird line\twith   spaces  "
    normalized = normalize_text(raw)
    assert normalized == "First sentence. Second sentence!\n\nThird line with spaces"
    assert split_sentences(raw) == ["First sentence.", "Second sentence!", "Third line with spaces"]


def test_short_page_gives_one_chunk():
    text = "Round robin scheduling gives each process a quantum."
    assert chunk_page_text(text) == [text]


def test_chunking_splits_long_text_with_overlap_and_limits():
    sentences = [
        f"Sentence number {i} explains an operating system concept with enough words to matter."
        for i in range(60)
    ]
    text = " ".join(sentences)
    chunks = chunk_page_text(text)
    assert len(chunks) > 3
    assert all(0 < len(chunk) <= TARGET_CHARS for chunk in chunks)
    assert all(len(chunk) <= MAX_CHUNK_CHARS for chunk in chunks)
    # Overlap: the second chunk starts with the tail of the first chunk.
    overlap_prefix = chunks[1].split(" Sentence number")[0].strip()
    assert len(overlap_prefix) > 20
    assert overlap_prefix in chunks[0]
    # Sentence order is kept and the last sentence is present in the last chunk.
    import re

    first_indices = [int(re.search(r"Sentence number (\d+)", chunk).group(1)) for chunk in chunks]
    assert first_indices == sorted(first_indices)
    assert "Sentence number 59" in chunks[-1]


def test_chunking_hard_splits_a_single_huge_word():
    huge = "x" * 2500
    chunks = chunk_page_text(huge)
    assert len(chunks) >= 3
    assert all(len(chunk) <= TARGET_CHARS for chunk in chunks)
    assert "".join(chunks) == huge


def test_chunk_document_never_mixes_pages():
    pages = [
        PageText(page_number=1, text="Alpha page one content."),
        PageText(page_number=2, text="Beta page two content."),
        PageText(page_number=3, text="Gamma page three content."),
    ]
    specs = chunk_document(pages)
    assert [s.chunk_index for s in specs] == list(range(len(specs)))
    assert [s.page_number for s in specs] == [1, 2, 3]
    assert "Alpha" in specs[0].text and "Beta" not in specs[0].text
    assert "Beta" in specs[1].text and "Gamma" not in specs[1].text


def test_local_embedder_is_deterministic_normalized_and_lexical():
    assert PROVIDER == "local_lexical"
    assert MODEL == "local-lexical-hash-v1"
    assert SEMANTIC is False
    assert DIM == 384

    a = embed_text("Round robin scheduling gives each process a fixed time slice.")
    b = embed_text("Round robin scheduling gives each process a fixed time slice.")
    assert a == b
    assert len(a) == 384
    assert math.isclose(math.sqrt(sum(v * v for v in a)), 1.0, rel_tol=1e-9)

    related = embed_text("Round robin scheduling uses a quantum time slice for each process.")
    unrelated = embed_text("Chlorophyll absorbs light energy during photosynthesis in plants.")
    assert cosine(a, related) > 0.2
    # Hash collisions can give unrelated text a small similarity; it must stay
    # much lower than related text (the relevance gate handles the rest).
    assert cosine(a, unrelated) < 0.1
    assert cosine(a, unrelated) < cosine(a, related) / 2

    empty = embed_text("the and of to a")
    assert empty == [0.0] * 384
    assert cosine(empty, a) == 0.0


def test_tokenization_and_content_terms():
    assert tokenize("B-tree INDEX, b-tree!") == ["b", "tree", "index", "b", "tree"]
    terms = content_terms("What is the B-tree index speed up in 2 pages?")
    assert "what" not in terms and "is" not in terms and "the" not in terms
    assert "tree" in terms and "index" in terms and "2" in terms
    assert "b" not in terms


def test_build_query_follow_up_rule():
    assert build_query("What is its quantum?") == "What is its quantum?"
    assert build_query("What is its quantum?", "Explain round robin scheduling.") == (
        "Explain round robin scheduling. What is its quantum?"
    )
    assert build_query("Explain the least recently used page policy") == (
        "Explain the least recently used page policy"
    )
