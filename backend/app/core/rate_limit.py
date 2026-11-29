"""In-process sliding-window rate limiter (sufficient for a single local server)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from app.core.config import get_settings
from app.core.errors import RateLimitedError


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: float) -> None:
        if not get_settings().rate_limit_enabled:
            return
        now = time.monotonic()
        with self._lock:
            events = self._events[key]
            while events and now - events[0] > window_seconds:
                events.popleft()
            if len(events) >= limit:
                retry = int(window_seconds - (now - events[0])) + 1
                raise RateLimitedError(
                    f"Too many requests. Try again in {retry} seconds.",
                    details={"retry_after": retry},
                )
            events.append(now)
            if len(self._events) > 10_000:  # bound memory
                stale = [k for k, v in self._events.items() if not v or now - v[-1] > 3600]
                for k in stale:
                    del self._events[k]

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


limiter = SlidingWindowLimiter()
