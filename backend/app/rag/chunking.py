"""Page-bound text chunking.

Chunks never cross page boundaries so every chunk maps to exactly one PDF page.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

TARGET_CHARS = 900
OVERLAP_CHARS = 150
MAX_CHUNK_CHARS = 1200


@dataclass(frozen=True)
class PageText:
    page_number: int
    text: str


@dataclass(frozen=True)
class ChunkSpec:
    page_number: int
    chunk_index: int
    text: str


def normalize_ws(text: str) -> str:
    return " ".join(text.split())


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t\f\v]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sentences(text: str) -> list[str]:
    """Split normalized text into sentences. Each returned string is verbatim
    text from the page (after whitespace normalization)."""
    text = normalize_text(text)
    if not text:
        return []
    parts: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        for piece in re.split(r"(?<=[.!?])\s+", line):
            piece = piece.strip()
            if piece:
                parts.append(piece)
    return parts


def _split_long_unit(unit: str, max_chars: int) -> list[str]:
    words = unit.split(" ")
    pieces: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            for i in range(0, len(word), max_chars):
                pieces.append(word[i : i + max_chars])
            continue
        candidate = f"{current} {word}".strip() if current else word
        if len(candidate) <= max_chars:
            current = candidate
        else:
            pieces.append(current)
            current = word
    if current:
        pieces.append(current)
    return pieces


def _tail_overlap(text: str, overlap_chars: int) -> str:
    if overlap_chars <= 0 or len(text) <= overlap_chars:
        return ""
    tail = text[-overlap_chars:]
    if " " not in tail:
        # Mid-word (for example a split long token): do not overlap, so every
        # chunk stays a verbatim substring of its page.
        return ""
    tail = tail.split(" ", 1)[1]
    return tail.strip()


def chunk_page_text(
    text: str,
    *,
    target_chars: int = TARGET_CHARS,
    overlap_chars: int = OVERLAP_CHARS,
) -> list[str]:
    text = normalize_text(text)
    if not text:
        return []
    if len(text) <= target_chars:
        return [text]

    units: list[str] = []
    for sentence in split_sentences(text):
        if len(sentence) <= target_chars:
            units.append(sentence)
        else:
            units.extend(_split_long_unit(sentence, target_chars))

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current} {unit}".strip() if current else unit
        if not current or len(candidate) <= target_chars:
            current = candidate
            continue
        chunks.append(current)
        overlap = _tail_overlap(current, overlap_chars)
        base = f"{overlap} {unit}".strip() if overlap else unit
        current = base if len(base) <= target_chars else unit
    if current:
        chunks.append(current)
    return [c for c in chunks if c]


def chunk_document(
    pages: list[PageText],
    *,
    target_chars: int = TARGET_CHARS,
    overlap_chars: int = OVERLAP_CHARS,
) -> list[ChunkSpec]:
    specs: list[ChunkSpec] = []
    index = 0
    for page in pages:
        for piece in chunk_page_text(page.text, target_chars=target_chars, overlap_chars=overlap_chars):
            specs.append(ChunkSpec(page_number=page.page_number, chunk_index=index, text=piece))
            index += 1
    return specs
