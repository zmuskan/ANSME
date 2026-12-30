"""
In-process rate limiting for expensive endpoints.

A small sliding-window limiter keyed by authenticated user ID (or client IP
for public endpoints). It is thread-safe and works from both sync and async
handlers.

Limitation: state is per process. With several worker processes or replicas
the effective limit is multiplied by the number of processes; move the
counters to Redis (or similar) before scaling horizontally.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

__all__ = [
    "InFlightLimiter",
    "SlidingWindowLimiter",
    "client_ip",
    "limiters",
    "reset_all_limiters",
]


class SlidingWindowLimiter:
    """Allow at most ``limit`` units per ``window_seconds`` for each key."""

    def __init__(
        self,
        name: str,
        limit: int,
        window_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 50_000,
    ) -> None:
        self.name = name
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._max_keys = max_keys
        self._events: dict[str, deque[tuple[float, int]]] = {}
        self._lock = threading.Lock()

    def _prune(self, events: deque[tuple[float, int]], now: float) -> int:
        while events and events[0][0] <= now - self.window:
            events.popleft()
        return sum(cost for _, cost in events)

    def hit(self, key: str, cost: int = 1) -> None:
        """
        Record ``cost`` units for ``key``.

        Raises:
            HTTPException: 429 with ``Retry-After`` when the limit would be
                exceeded. Nothing is recorded in that case.
        """
        if not get_settings().rate_limit_enabled:
            return
        now = self._clock()
        with self._lock:
            events = self._events.get(key)
            if events is None:
                if len(self._events) >= self._max_keys:
                    self._evict(now)
                events = self._events.setdefault(key, deque())
            used = self._prune(events, now)
            if used + cost > self.limit:
                retry_after = (
                    max(1, math.ceil(events[0][0] + self.window - now)) if events else 1
                )
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded for {self.name}. Try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
            events.append((now, cost))

    def _evict(self, now: float) -> None:
        for key in list(self._events):
            if not self._prune(self._events[key], now):
                del self._events[key]
        if len(self._events) >= self._max_keys:
            # Still full: drop the oldest key rather than grow without bound.
            self._events.pop(next(iter(self._events)))

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


class InFlightLimiter:
    """Cap the number of concurrent operations per key."""

    def __init__(self, name: str, limit: int) -> None:
        self.name = name
        self.limit = limit
        self._counts: dict[str, int] = {}
        self._lock = threading.Lock()

    @contextmanager
    def acquire(self, key: str) -> Iterator[None]:
        enabled = get_settings().rate_limit_enabled
        if enabled:
            with self._lock:
                if self._counts.get(key, 0) >= self.limit:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=(
                            f"Too many concurrent {self.name} requests. "
                            "Wait for the current one to finish."
                        ),
                        headers={"Retry-After": "5"},
                    )
                self._counts[key] = self._counts.get(key, 0) + 1
        try:
            yield
        finally:
            if enabled:
                with self._lock:
                    remaining = self._counts.get(key, 1) - 1
                    if remaining <= 0:
                        self._counts.pop(key, None)
                    else:
                        self._counts[key] = remaining

    def reset(self) -> None:
        with self._lock:
            self._counts.clear()


class _Limiters:
    """Process-wide limiter instances, built from settings on first use."""

    def __init__(self) -> None:
        settings = get_settings()
        self.analyze_requests = SlidingWindowLimiter(
            "analysis requests", settings.analyze_requests_per_minute, 60
        )
        self.analyze_urls = SlidingWindowLimiter(
            "analysed URLs", settings.analyze_urls_per_hour, 3600
        )
        self.analyze_in_flight = InFlightLimiter(
            "analysis", settings.analyze_max_in_flight_per_user
        )
        self.compare_requests = SlidingWindowLimiter(
            "comparisons", settings.compare_requests_per_minute, 60
        )
        # Parsing only: no fetch and no storage.
        self.preview_requests = SlidingWindowLimiter("requirement previews", 60, 60)
        self.public_requests = SlidingWindowLimiter(
            "public requests", settings.public_requests_per_minute, 60
        )

    def all(self) -> tuple[SlidingWindowLimiter | InFlightLimiter, ...]:
        return (
            self.analyze_requests,
            self.analyze_urls,
            self.analyze_in_flight,
            self.compare_requests,
            self.preview_requests,
            self.public_requests,
        )


limiters = _Limiters()


def reset_all_limiters() -> None:
    for limiter in limiters.all():
        limiter.reset()


def client_ip(request: Request) -> str:
    """
    Client address used for unauthenticated rate limits.

    Uses the socket peer address. When deployed behind a reverse proxy, run
    uvicorn with ``--proxy-headers --forwarded-allow-ips=<proxy>`` so this
    is the real client address rather than the proxy's.
    """
    return request.client.host if request.client else "unknown"
