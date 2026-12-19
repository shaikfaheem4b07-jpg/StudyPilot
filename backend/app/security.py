"""Password hashing, session tokens, CSRF origin checks and login throttling."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import Type

# Argon2id (RFC 9106) with explicit parameters. Hashes carry their parameters,
# so parameters can be raised later and old hashes are upgraded on login.
_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Used to equalise work when an email does not exist.
_DUMMY_HASH = _hasher.hash("studypilot-dummy-password-for-timing")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> tuple[bool, bool]:
    """Return (is_valid, needs_rehash)."""
    try:
        _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, False
    return True, _hasher.check_needs_rehash(password_hash)


def dummy_verify(password: str) -> None:
    try:
        _hasher.verify(_DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        pass


def generate_session_token() -> tuple[str, str]:
    """Return (raw token for the cookie, sha256 hash for the database)."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def origin_allowed(source: str | None, host: str | None, allowed_origins: list[str]) -> bool:
    """CSRF defence: unsafe requests need an Origin (or Referer) that is this
    same-origin or explicitly allowed."""
    if not source or source == "null":
        return False
    parsed = urlsplit(source)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    candidate = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    if host and parsed.netloc.lower() == host.lower():
        return True
    return candidate in allowed_origins or candidate.lower() in {o.lower() for o in allowed_origins}


def source_from_headers(origin: str | None, referer: str | None) -> str | None:
    if origin:
        return origin
    if referer:
        parsed = urlsplit(referer)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    return None


class LoginThrottle:
    """In-memory failed-login limiter per (client, email) key.

    Phase 1 limitation: state is per process. Move to a shared store (Redis or
    the database) when the API runs with several workers.
    """

    def __init__(self, max_failures: int = 5, window_seconds: int = 900) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> list[float]:
        items = [t for t in self._failures.get(key, []) if now - t < self.window_seconds]
        if items:
            self._failures[key] = items
        else:
            self._failures.pop(key, None)
        return items

    def blocked_seconds(self, key: str) -> int | None:
        now = time.monotonic()
        with self._lock:
            items = self._prune(key, now)
            if len(items) >= self.max_failures:
                retry_after = self.window_seconds - (now - items[0])
                return max(1, int(retry_after) + 1)
            return None

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            items = self._prune(key, now)
            items.append(now)
            self._failures[key] = items

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
