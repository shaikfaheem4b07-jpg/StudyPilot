"""PDF text extraction per page with honest failure modes."""
from __future__ import annotations

import os

from pypdf import PdfReader

from app.rag.chunking import PageText, normalize_text
from app.rag.errors import (
    MSG_CORRUPT_PDF,
    MSG_EMPTY_PDF,
    MSG_ENCRYPTED_PDF,
    MSG_SCANNED_OR_EMPTY,
    IngestError,
)

# Below this many non-whitespace characters across all pages, the PDF is
# treated as scanned or empty instead of "ready with no content".
MIN_EXTRACTED_CHARS = 10


def extract_pdf(path: str | os.PathLike[str]) -> list[PageText]:
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise IngestError("corrupt_pdf", MSG_CORRUPT_PDF) from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except Exception:
            decrypted = 0
        if not decrypted:
            raise IngestError("encrypted_pdf", MSG_ENCRYPTED_PDF)

    try:
        raw_pages = list(reader.pages)
    except Exception as exc:
        raise IngestError("corrupt_pdf", MSG_CORRUPT_PDF) from exc

    if not raw_pages:
        raise IngestError("empty_pdf", MSG_EMPTY_PDF)

    pages: list[PageText] = []
    try:
        for number, page in enumerate(raw_pages, start=1):
            raw_text = page.extract_text() or ""
            text = normalize_text(raw_text)
            pages.append(PageText(page_number=number, text=text))
    except Exception as exc:
        raise IngestError("corrupt_pdf", MSG_CORRUPT_PDF) from exc

    total_chars = sum(len(p.text) for p in pages)
    if total_chars == 0:
        raise IngestError("scanned_or_empty", MSG_SCANNED_OR_EMPTY)
    # Count non-whitespace characters for the minimum-content check.
    non_ws = sum(len("".join(p.text.split())) for p in pages)
    if non_ws < MIN_EXTRACTED_CHARS:
        raise IngestError("scanned_or_empty", MSG_SCANNED_OR_EMPTY)
    return pages
