"""Lightweight in-memory sliding-window rate limiter for public demo write endpoints."""

from __future__ import annotations

import math
import threading
import time
from collections import deque

from fastapi import HTTPException, Request, status

from src.core.config import get_settings


class SlidingWindowRateLimiter:
    """Thread-safe per-client sliding-window rate limiter with zero external dependencies."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, *, now: float | None = None) -> tuple[bool, int]:
        """Record a request for ``key`` and return ``(allowed, retry_after_seconds)``."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds

        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                retry_after = max(1, math.ceil(self.window_seconds - (ts - bucket[0])))
                return False, retry_after

            bucket.append(ts)
            return True, 0

    def reset(self) -> None:
        """Clear all tracked request timestamps (useful in tests)."""
        with self._lock:
            self._buckets.clear()


_DEFAULT_WRITE_LIMITER: SlidingWindowRateLimiter | None = None


def get_write_rate_limiter() -> SlidingWindowRateLimiter:
    """Return the singleton sliding-window rate limiter configured from Settings."""
    global _DEFAULT_WRITE_LIMITER
    if _DEFAULT_WRITE_LIMITER is None:
        cfg = get_settings()
        _DEFAULT_WRITE_LIMITER = SlidingWindowRateLimiter(
            max_requests=cfg.write_rate_limit_requests,
            window_seconds=cfg.write_rate_limit_window_seconds,
        )
    return _DEFAULT_WRITE_LIMITER


def reset_write_rate_limiter() -> None:
    """Reset the singleton write rate limiter state."""
    global _DEFAULT_WRITE_LIMITER
    if _DEFAULT_WRITE_LIMITER is not None:
        _DEFAULT_WRITE_LIMITER.reset()


def _extract_client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first_hop = forwarded.split(",")[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def enforce_write_rate_limit(request: Request) -> None:
    """FastAPI dependency enforcing rate limits on state-mutating endpoints."""
    limiter = get_write_rate_limiter()
    client_key = f"{_extract_client_key(request)}:{request.url.path}"
    allowed, retry_after = limiter.check(client_key)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Rate limit exceeded ({limiter.max_requests} requests per "
                f"{limiter.window_seconds}s). Retry after {retry_after}s."
            ),
            headers={"Retry-After": str(retry_after)},
        )
