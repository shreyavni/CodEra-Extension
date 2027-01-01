"""Request-safety primitives shared by the FastAPI app.

Contains environment-driven limits, the in-memory sliding-window rate limiter,
the review concurrency slot guard, client IP extraction, and secret redaction.
Kept free of route definitions so `main.py` stays focused on HTTP endpoints.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Any


class SlidingWindowLimiter:
    """In-memory per-key sliding-window rate limiter (single-process deployments)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str], deque[float]] = {}

    def check(
        self,
        bucket: str,
        client_key: str,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        if limit <= 0 or window_seconds <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            key = (bucket, client_key)
            events = self._events.setdefault(key, deque())
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(window_seconds - (now - events[0])) + 1)
                return False, retry_after
            events.append(now)
            if len(self._events) > 5000:
                stale = [
                    stale_key
                    for stale_key, stale_events in self._events.items()
                    if stale_key != key
                    and (not stale_events or stale_events[-1] <= cutoff)
                ]
                for stale_key in stale:
                    self._events.pop(stale_key, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


def env_int(name: str, default: int, minimum: int = 0) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, value)


def max_request_bytes() -> int:
    return env_int("REVLO_MAX_REQUEST_BYTES", 1_000_000, minimum=1024)


def max_concurrent_reviews() -> int:
    return env_int("REVLO_MAX_CONCURRENT_REVIEWS", 4, minimum=1)


def review_rate_limit() -> int:
    return env_int("REVLO_RATE_LIMIT_REVIEWS", 20, minimum=0)


def feedback_rate_limit() -> int:
    return env_int("REVLO_RATE_LIMIT_FEEDBACK", 120, minimum=0)


def rate_window_seconds() -> int:
    return env_int("REVLO_RATE_LIMIT_WINDOW_SECONDS", 300, minimum=1)


def rate_limit_ip_multiplier() -> int:
    """Multiplier for the shared per-IP bucket in hosted mode.

    A single public IP (office/college NAT, CGNAT) can legitimately host several
    extension installs, so the shared per-IP cap is higher than the per-client cap.
    """
    return env_int("REVLO_RATE_LIMIT_IP_MULTIPLIER", 3, minimum=1)


_ACTIVE_REVIEWS = 0
_REVIEW_SLOT_LOCK = threading.Lock()


@contextmanager
def review_slot():
    """Limits simultaneous review executions per process.

    Raises `ReviewLimitExceeded` when the cap is reached; `main.py` maps that
    to an HTTP 429 response.
    """
    global _ACTIVE_REVIEWS
    limit = max_concurrent_reviews()
    with _REVIEW_SLOT_LOCK:
        if limit <= _ACTIVE_REVIEWS:
            raise ReviewLimitExceeded()
        _ACTIVE_REVIEWS += 1
    try:
        yield
    finally:
        with _REVIEW_SLOT_LOCK:
            _ACTIVE_REVIEWS = max(0, _ACTIVE_REVIEWS - 1)


class ReviewLimitExceeded(Exception):
    """Raised when the concurrent review cap is reached."""


def active_reviews() -> int:
    """Number of review pipelines currently holding a concurrency slot."""
    with _REVIEW_SLOT_LOCK:
        return _ACTIVE_REVIEWS


def client_ip(request: Any) -> str:
    """Best-effort source IP for hosted rate limiting (trusts proxy XFF first hop)."""
    if request is None:
        return ""
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded[:64]
    return (request.client.host if request.client else "")[:64] or "unknown"


def redact_secrets(text: object, *secrets: str | None) -> str:
    """Removes caller-supplied secrets from error text before logging/returning it."""
    value = str(text)
    for secret in secrets:
        if secret and len(secret) >= 4:
            value = value.replace(secret, "[redacted]")
    return value
