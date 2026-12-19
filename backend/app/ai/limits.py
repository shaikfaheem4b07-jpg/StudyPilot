"""In-memory rate limits, circuit breaker and concurrency guard for AI calls.

Phase 2 limitation: these live in one API process. Move them to a shared
store when the API runs with several workers.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Callable, Iterator


class SlidingWindowLimiter:
    def __init__(self, window_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.window_seconds = window_seconds
        self._clock = clock
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int) -> bool:
        if limit <= 0:
            return True
        now = self._clock()
        with self._lock:
            events = self._events.setdefault(key, deque())
            while events and now - events[0] >= self.window_seconds:
                events.popleft()
            if len(events) >= limit:
                return False
            events.append(now)
            return True

    def count(self, key: str) -> int:
        now = self._clock()
        with self._lock:
            events = self._events.get(key)
            if not events:
                return 0
            while events and now - events[0] >= self.window_seconds:
                events.popleft()
            return len(events)


class CircuitBreaker:
    """Per-provider circuit breaker: open after repeated failures, then fail fast."""

    def __init__(
        self,
        failure_threshold: int = 5,
        cooldown_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = max(1, failure_threshold)
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._state: dict[str, dict] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self._clock()
        with self._lock:
            state = self._state.get(key)
            if not state or not state.get("opened_until"):
                return True
            if now >= state["opened_until"]:
                # Cooldown finished: allow a trial request.
                state["failures"] = 0
                state["opened_until"] = None
                return True
            return False

    def record_success(self, key: str) -> None:
        with self._lock:
            self._state[key] = {"failures": 0, "opened_until": None}

    def record_failure(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            state = self._state.setdefault(key, {"failures": 0, "opened_until": None})
            state["failures"] += 1
            if state["failures"] >= self.failure_threshold:
                state["opened_until"] = now + self.cooldown_seconds

    def state(self, key: str) -> dict:
        with self._lock:
            state = self._state.get(key)
            return dict(state) if state else {"failures": 0, "opened_until": None}


class ConcurrencyLimitReached(Exception):
    pass


class ConcurrencyGuard:
    def __init__(self, max_concurrent: int = 2) -> None:
        self.max_concurrent = max_concurrent
        self._counts: dict[str, int] = {}
        self._lock = threading.Lock()

    @contextmanager
    def slot(self, key: str) -> Iterator[None]:
        if self.max_concurrent > 0:
            with self._lock:
                count = self._counts.get(key, 0)
                if count >= self.max_concurrent:
                    raise ConcurrencyLimitReached()
                self._counts[key] = count + 1
        else:
            with self._lock:
                self._counts[key] = self._counts.get(key, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                remaining = self._counts.get(key, 1) - 1
                if remaining <= 0:
                    self._counts.pop(key, None)
                else:
                    self._counts[key] = remaining
