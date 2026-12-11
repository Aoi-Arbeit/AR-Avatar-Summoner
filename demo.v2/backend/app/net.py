from __future__ import annotations

import httpx
from fastapi import Request

from .config import get_settings

TURNSTILE_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def client_ip(request: Request) -> str:
    """Real client IP. Only trusts the configured proxy header (e.g. CF-Connecting-IP)."""
    s = get_settings()
    if s.trusted_ip_header:
        v = request.headers.get(s.trusted_ip_header)
        if v:
            return v.strip()
    if s.trust_x_forwarded_for:
        v = request.headers.get("x-forwarded-for")
        if v:
            return v.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def verify_turnstile(token: str | None, ip: str) -> bool:
    s = get_settings()
    if not s.turnstile_enabled:
        return True
    if not token:
        return False
    try:
        r = httpx.post(TURNSTILE_URL, data={"secret": s.turnstile_secret, "response": token, "remoteip": ip}, timeout=5.0)
        return bool(r.json().get("success"))
    except Exception:
        return False
