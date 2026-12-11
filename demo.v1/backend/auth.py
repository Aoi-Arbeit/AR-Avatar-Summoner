from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from .config import settings

oauth2_scheme = HTTPBearer(auto_error=False)


def create_access_token(subject: str, expires_delta: Optional[timedelta] = None) -> str:
    if not isinstance(subject, str) or not subject:
        raise ValueError('subject is required')
    lifetime = expires_delta if expires_delta is not None else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    expire = datetime.now(timezone.utc) + lifetime
    return jwt.encode({'sub': subject, 'exp': expire}, settings.SECRET_KEY, algorithm='HS256')


def verify_token(token: str) -> Optional[str]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'],
                             options={'require_exp': True, 'require_sub': True})
        subject = payload.get('sub')
        return subject if isinstance(subject, str) and subject else None
    except (JWTError, ValueError, TypeError):
        return None


async def get_current_character_id(credentials: Optional[HTTPAuthorizationCredentials] = Depends(oauth2_scheme)) -> str:
    subject = verify_token(credentials.credentials) if credentials else None
    if not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='認証が必要です',
                            headers={'WWW-Authenticate': 'Bearer'})
    return subject
