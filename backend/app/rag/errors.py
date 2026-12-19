"""Document ingestion errors with honest, user-facing messages."""
from __future__ import annotations


class IngestError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


MSG_CORRUPT_PDF = "The file is not a readable PDF. It may be damaged."
MSG_ENCRYPTED_PDF = "This PDF is password-protected. Remove the password and upload it again."
MSG_SCANNED_OR_EMPTY = (
    "No extractable text was found. This looks like a scanned PDF. OCR is not available yet."
)
MSG_EMPTY_PDF = "The PDF has no pages."
MSG_FILE_MISSING = "The stored file is missing. Upload the document again."
