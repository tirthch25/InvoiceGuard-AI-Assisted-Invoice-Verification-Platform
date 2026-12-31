"""Thread-safe sliding-window login rate limiter.

Note: In serverless deployments (e.g., Vercel Functions), this in-memory limiter
throttles brute-force attempts per warm instance. For global distributed limits
across all instances, pair it with edge/WAF rate limiting (such as Vercel WAF).
"""

from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque


class LoginRateLimiter:
    """Track failed login attempts inside a sliding time window."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float, window_seconds: int) -> deque[float]:
        cutoff = now - window_seconds
        bucket = self._failures[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def retry_after(self, keys: list[str], *, max_attempts: int, window_seconds: int) -> int | None:
        """Return seconds until retry is allowed if any key exceeded max_attempts, else None."""
        now = time.monotonic()
        with self._lock:
            wait = 0
            for key in keys:
                bucket = self._prune(key, now, window_seconds)
                if len(bucket) >= max_attempts:
                    remaining = max(1, math.ceil((bucket[0] + window_seconds) - now))
                    wait = max(wait, remaining)
            return wait or None

    def record_failure(self, keys: list[str], *, window_seconds: int) -> None:
        now = time.monotonic()
        with self._lock:
            for key in keys:
                bucket = self._prune(key, now, window_seconds)
                bucket.append(now)

    def clear(self, keys: list[str]) -> None:
        with self._lock:
            for key in keys:
                self._failures.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()


_login_limiter = LoginRateLimiter()


def get_login_rate_limiter() -> LoginRateLimiter:
    return _login_limiter


def reset_login_rate_limiter() -> None:
    _login_limiter.reset()
