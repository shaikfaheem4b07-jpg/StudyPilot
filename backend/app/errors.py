"""Consistent API error shape: {"error": {"code": ..., "message": ...}}."""
from __future__ import annotations


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        headers: dict[str, str] | None = None,
        details: list | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers or {}
        self.details = details


def error_body(code: str, message: str, details: list | None = None) -> dict:
    error: dict = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"error": error}


def not_found() -> AppError:
    """One generic 404 so other users' records are indistinguishable from absent ones."""
    return AppError(404, "not_found", "Resource not found.")


def unauthorized() -> AppError:
    return AppError(401, "not_authenticated", "Authentication is required.")
