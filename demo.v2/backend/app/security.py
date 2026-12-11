from __future__ import annotations

import secrets
import time

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Header

from .config import get_settings
from .errors import ApiError

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"   # 32 chars, no 0/1/I/O, uppercase only
_ph = PasswordHasher()                           # Argon2id with per-hash random salt


def random_code(n: int = 6) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


def new_character_id() -> str:
    return "CHAR-" + random_code(6)


def hash_code(code: str) -> str:
    return _ph.hash(code)


def verify_code(hashed: str, code: str) -> bool:
    try:
        return _ph.verify(hashed, code)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


# a fixed hash so unknown IDs cost the same Argon2 time as real ones (timing side channel)
_DUMMY_HASH = _ph.hash(random_code(6))


def burn_verify(code: str):
    verify_code(_DUMMY_HASH, code)


def issue_token(character_id: str) -> tuple[str, int]:
    s = get_settings()
    now = int(time.time())
    payload = {"sub": character_id, "iat": now, "exp": now + s.jwt_ttl_seconds, "typ": "character"}
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256"), s.jwt_ttl_seconds


def require_token(authorization: str | None = Header(default=None)) -> str:
    """Returns the token's subject (character_id)."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "TOKEN_EXPIRED", "認証トークンがありません。再ログインしてください。")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.ExpiredSignatureError:
        raise ApiError(401, "TOKEN_EXPIRED", "認証の有効期限が切れました。再ログインしてください。")
    except jwt.PyJWTError:
        raise ApiError(401, "TOKEN_EXPIRED", "認証トークンが無効です。再ログインしてください。")
    return str(payload["sub"])
