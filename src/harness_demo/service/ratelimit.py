"""Per-user rate limits: a token bucket.

Each user has a bucket of `per_minute` tokens that refills continuously; a
request takes one. In memory here (one process). With many API containers,
the same interface would be backed by Redis so all replicas share buckets.
"""
from __future__ import annotations

import threading
import time
from typing import Protocol


class RateLimiter(Protocol):
    def allow(self, key: str) -> bool: ...


class TokenBucket:
    def __init__(self, per_minute: int, clock=time.monotonic):
        self.rate, self.cap, self.clock = per_minute / 60.0, float(per_minute), clock
        self.buckets: dict[str, tuple[float, float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        with self.lock:
            now = self.clock()
            tokens, last = self.buckets.get(key, (self.cap, now))
            tokens = min(self.cap, tokens + (now - last) * self.rate)
            ok = tokens >= 1
            self.buckets[key] = (tokens - 1 if ok else tokens, now)
            return ok
