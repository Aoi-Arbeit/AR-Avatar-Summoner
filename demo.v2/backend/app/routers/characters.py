from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import security
from ..config import get_settings
from ..db import Character, get_session
from ..errors import ApiError
from ..net import client_ip, verify_turnstile
from ..ratelimit import get_store
from ..schemas import AuthRequest, AuthResponse, CharacterOut, CreateRequest, CreateResponse, UpdateRequest, clean_name

router = APIRouter(prefix="/characters", tags=["characters"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _out(c: Character) -> CharacterOut:
    return CharacterOut(character_id=c.id, name=c.name, parts_config=c.parts_config,
                        updated_at=_aware(c.updated_at), expires_at=_aware(c.expires_at))


def _load_owned(db: Session, character_id: str, sub: str) -> Character:
    if sub != character_id:
        raise ApiError(403, "FORBIDDEN_RESOURCE", "このキャラクターへのアクセス権がありません。")
    c = db.get(Character, character_id)
    if c is None:
        raise ApiError(404, "CHARACTER_NOT_FOUND", "キャラクターが見つかりません。")
    if _aware(c.expires_at) <= _now():
        raise ApiError(410, "CHARACTER_EXPIRED", "このキャラクターは有効期限が切れています。")
    return c


@router.post("", status_code=201, response_model=CreateResponse)
def create_character(body: CreateRequest, request: Request, db: Session = Depends(get_session)):
    s = get_settings()
    ip = client_ip(request)
    retry = get_store().hit(f"create:ip:{ip}", s.create_ip_limit, s.create_ip_window)
    if retry:
        raise ApiError(429, "RATE_LIMIT_EXCEEDED", "作成回数の上限に達しました。しばらくしてから再試行してください。", retry)
    if not verify_turnstile(body.turnstile_token, ip):
        raise ApiError(400, "VALIDATION_ERROR", "Bot検証に失敗しました。ページを再読み込みしてください。")

    code = security.random_code(6)
    now = _now()
    expires = now + timedelta(days=s.character_ttl_days)
    stored = body.parts_config.to_storage()
    for _attempt in range(5):
        cid = security.new_character_id()
        c = Character(id=cid, name=clean_name(body.name), access_code_hash=security.hash_code(code),
                      parts_config=stored, created_at=now, updated_at=now, expires_at=expires)
        db.add(c)
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
    else:
        raise ApiError(503, "ID_GENERATION_FAILED", "IDの発行に失敗しました。再試行してください。")

    token, ttl = security.issue_token(cid)
    base = s.public_app_url.rstrip("/")
    return CreateResponse(character_id=cid, access_code=code, token=token, expires_in=ttl,
                          qr_payload=f"{base}/ar#id={cid}&code={code}", created_at=now, expires_at=expires)


@router.post("/auth", response_model=AuthResponse)
def auth_character(body: AuthRequest, request: Request, db: Session = Depends(get_session)):
    s = get_settings()
    store = get_store()
    ip = client_ip(request)
    cid = body.character_id
    for key in (f"auth:ip:{ip}", f"auth:char:{cid}"):
        wait = store.blocked_for(key)
        if wait:
            raise ApiError(429, "RATE_LIMIT_EXCEEDED", f"認証の試行回数が上限を超えました。{max(1, round(wait / 60))}分後に再試行してください。", wait)

    c = db.get(Character, cid)
    ok = security.verify_code(c.access_code_hash, body.access_code) if c else (security.burn_verify(body.access_code) or False)
    if not ok:
        b1 = store.fail(f"auth:ip:{ip}", s.auth_ip_fail_limit, s.auth_ip_fail_window, s.auth_ip_block_seconds)
        b2 = store.fail(f"auth:char:{cid}", s.auth_char_fail_limit, s.auth_char_fail_window, s.auth_char_block_seconds)
        if b1 or b2:
            wait = max(b1, b2)
            raise ApiError(429, "RATE_LIMIT_EXCEEDED", f"認証の試行回数が上限を超えました。{round(wait / 60)}分後に再試行してください。", wait)
        # unknown IDs also return 401 so IDs cannot be enumerated through this endpoint
        raise ApiError(401, "INVALID_CREDENTIALS", "キャラクターIDまたはアクセスコードが正しくありません。")
    if _aware(c.expires_at) <= _now():
        raise ApiError(410, "CHARACTER_EXPIRED", "このキャラクターは有効期限が切れています。")
    store.clear(f"auth:char:{cid}")
    token, ttl = security.issue_token(cid)
    return AuthResponse(token=token, expires_in=ttl, character=_out(c))


@router.get("/{character_id}", response_model=CharacterOut)
def get_character(character_id: str, sub: str = Depends(security.require_token), db: Session = Depends(get_session)):
    return _out(_load_owned(db, character_id, sub))


@router.put("/{character_id}", response_model=CharacterOut)
def update_character(character_id: str, body: UpdateRequest, sub: str = Depends(security.require_token),
                     db: Session = Depends(get_session)):
    c = _load_owned(db, character_id, sub)
    if body.name is not None:
        c.name = clean_name(body.name)
    c.parts_config = body.parts_config.to_storage()
    c.updated_at = _now()
    db.commit()
    return _out(c)


@router.delete("/{character_id}", status_code=204, response_class=Response)
def delete_character(character_id: str, sub: str = Depends(security.require_token), db: Session = Depends(get_session)):
    c = _load_owned(db, character_id, sub)
    db.delete(c)
    db.commit()
    return Response(status_code=204)
