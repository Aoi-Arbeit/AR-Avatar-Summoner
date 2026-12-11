"""Single-process authentication limiter; do not trust forwarded headers here."""
import math
import time
from collections import deque
from threading import RLock

from fastapi import HTTPException, Request
from .config import settings

_lock = RLock()
_attempts: dict[str, deque[float]] = {}
_blocks: dict[str, float] = {}


def _now() -> float:
    return time.monotonic()


def _cleanup() -> None:
    now = _now()
    cutoff = now - settings.RATE_LIMIT_WINDOW_MINUTES * 60
    for key, timestamps in list(_attempts.items()):
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()
        if not timestamps:
            del _attempts[key]
    for key, until in list(_blocks.items()):
        if until <= now:
            del _blocks[key]


def is_blocked(key: str) -> bool:
    with _lock:
        _cleanup()
        return key in _blocks


def record_failure(key: str) -> None:
    with _lock:
        _cleanup()
        now = _now()
        attempts = _attempts.setdefault(key, deque())
        attempts.append(now)
        if len(attempts) >= settings.RATE_LIMIT_MAX_ATTEMPTS:
            _blocks[key] = now + settings.RATE_LIMIT_BLOCK_MINUTES * 60
            _attempts.pop(key, None)


def clear_failures(key: str) -> None:
    with _lock:
        _attempts.pop(key, None)
        # A successful concurrent login must not cancel an active block.


def rate_limit_dependency(request: Request) -> None:
    key = f'auth:{request.client.host if request.client else "unknown"}'
    with _lock:
        _cleanup()
        remaining = _blocks.get(key, 0) - _now()
        if remaining > 0:
            raise HTTPException(status_code=429, detail='認証に失敗しすぎています。しばらく経ってから再試行してください。',
                                headers={'Retry-After': str(max(1, math.ceil(remaining)))})
