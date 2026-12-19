"""Citation validation.

Citation markers are always built from retrieved chunk rows (document id, page,
chunk id). The model never supplies page numbers. Any marker that does not map
to a retrieved citation, or whose supporting snippet is not on the cited page,
is removed and reported in `flags`.
"""
from __future__ import annotations

import re

from app.rag.chunking import normalize_ws

MARKER_RE = re.compile(r"\s*\[S(\d+)\]")


def validate_and_strip_citations(
    content: str,
    allowed: list[dict],
    page_texts: dict[tuple[str, int], str],
) -> tuple[str, list[dict], list[str]]:
    """Return (clean_content, used_citations, flags).

    allowed: citation dicts with marker, document_id, filename, page, chunk_id, snippet.
    page_texts: {(str(document_id), page_number): extracted_page_text}
    """
    by_marker = {c["marker"]: c for c in allowed}
    used: dict[str, dict] = {}
    stripped: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        marker = f"[S{match.group(1)}]"
        citation = by_marker.get(marker)
        if citation is None:
            stripped.append(marker)
            return ""
        page_text = page_texts.get((str(citation["document_id"]), int(citation["page"])), "")
        snippet = normalize_ws(str(citation.get("snippet", "")))
        if not snippet or snippet not in normalize_ws(page_text):
            stripped.append(marker)
            return ""
        used[marker] = citation
        return match.group(0)

    clean = MARKER_RE.sub(_replace, content)
    clean = re.sub(r"[ \t]{2,}", " ", clean).strip()

    # Keep citations in the order their markers first appear in the answer.
    ordered_markers: list[str] = []
    for found in MARKER_RE.findall(clean):
        marker = f"[S{found}]"
        if marker not in ordered_markers:
            ordered_markers.append(marker)

    flags: list[str] = []
    if stripped:
        flags.append("invalid_citations_removed")
    return clean, [used[m] for m in ordered_markers if m in used], flags
