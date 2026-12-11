"""Rate limiting stores: Redis (production) or in-memory (local dev / single container)."""
from __future__ import annotations

import threading
import time
from typing import Protocol


class RateStore(Protocol):
    def blocked_for(self, key: str) -> int: ...
    def fail(self, key: str, limit: int, window: int, block: int) -> int: ...
    def hit(self, key: str, limit: int, window: int) -> int: ...
    def clear(self, key: str) -> None: ...


class MemoryStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._events: dict[str, list[float]] = {}
        self._blocks: dict[str, float] = {}

    def _prune(self, key: str, window: int, now: float):
        ev = [t for t in self._events.get(key, []) if now - t < window]
        self._events[key] = ev
        return ev

    def blocked_for(self, key: str) -> int:
        with self._lock:
            until = self._blocks.get(key, 0)
            rem = until - time.time()
            return int(rem) + 1 if rem > 0 else 0

    def fail(self, key, limit, window, block) -> int:
        """Register a failure. Returns block seconds if the limit is now exceeded."""
        now = time.time()
        with self._lock:
            ev = self._prune(key, window, now)
            ev.append(now)
            if len(ev) >= limit:
                self._blocks[key] = now + block
                self._events[key] = []
                return block
            return 0

    def hit(self, key, limit, window) -> int:
        """Counts an attempt; returns retry_after (>0) if over limit."""
        now = time.time()
        with self._lock:
            ev = self._prune(key, window, now)
            if len(ev) >= limit:
                return int(window - (now - ev[0])) + 1
            ev.append(now)
            return 0

    def clear(self, key):
        with self._lock:
            self._events.pop(key, None)


class RedisStore:
    def __init__(self, url: str):
        import redis
        self.r = redis.Redis.from_url(url, decode_responses=True)

    def blocked_for(self, key):
        ttl = self.r.ttl(f"rl:block:{key}")
        return int(ttl) if ttl and ttl > 0 else 0

    def fail(self, key, limit, window, block):
        k = f"rl:fail:{key}"
        p = self.r.pipeline()
        p.incr(k)
        p.expire(k, window, nx=True)
        n, _ = p.execute()
        if int(n) >= limit:
            self.r.set(f"rl:block:{key}", 1, ex=block)
            self.r.delete(k)
            return block
        return 0

    def hit(self, key, limit, window):
        k = f"rl:hit:{key}"
        p = self.r.pipeline()
        p.incr(k)
        p.expire(k, window, nx=True)
        n, _ = p.execute()
        if int(n) > limit:
            ttl = self.r.ttl(k)
            return int(ttl) if ttl and ttl > 0 else window
        return 0

    def clear(self, key):
        self.r.delete(f"rl:fail:{key}")


_store: RateStore | None = None


def get_store() -> RateStore:
    global _store
    if _store is None:
        from .config import get_settings
        url = get_settings().redis_url
        _store = RedisStore(url) if url else MemoryStore()
    return _store


def set_store(store: RateStore):
    global _store
    _store = store
