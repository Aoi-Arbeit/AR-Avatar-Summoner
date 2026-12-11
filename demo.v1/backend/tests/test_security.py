import hashlib
import os
from datetime import timedelta

os.environ['SECRET_KEY'] = 'test-only-0123456789-abcdefghijklmnopqrstuvwxyz'

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import crud, database, models, rate_limit
from backend.auth import create_access_token, verify_token
from backend.config import Settings, settings
from backend.main import app


@pytest.fixture
def client():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    def get_db():
        with session() as db:
            yield db
    app.dependency_overrides[database.get_db] = get_db
    rate_limit._attempts.clear()
    rate_limit._blocks.clear()
    with TestClient(app) as c:
        yield c, session
    app.dependency_overrides.clear()
    engine.dispose()


def test_config(monkeypatch):
    monkeypatch.delenv('SECRET_KEY', raising=False)
    with pytest.raises(ValueError):
        Settings(_env_file=None)
    for secret in ('short', 'change-me-in-production'):
        with pytest.raises(ValueError):
            Settings(_env_file=None, SECRET_KEY=secret)
    for origin in ('*', 'https://a.example/path', 'null'):
        with pytest.raises(ValueError):
            Settings(_env_file=None, SECRET_KEY='x' * 40, CORS_ORIGINS=origin)


def test_tokens():
    assert verify_token(create_access_token('CHAR-1')) == 'CHAR-1'
    assert verify_token(create_access_token('CHAR-1', timedelta(seconds=-10))) is None
    for claims in ({'sub': 'CHAR-1'}, {'exp': 9999999999}, {'sub': '', 'exp': 9999999999}, {'sub': 123, 'exp': 9999999999}):
        assert verify_token(jwt.encode(claims, settings.SECRET_KEY, algorithm='HS256')) is None
    assert verify_token(jwt.encode({'sub':'CHAR-1','exp':9999999999}, 'wrong', algorithm='HS256')) is None


def test_legacy_migration_and_new_hash(client):
    _, sessions = client
    with sessions() as db:
        ch = models.Character(id='CHAR-LEGACY', name='old', parts_config={}, access_code_hash=hashlib.sha256(b'ABC234').hexdigest())
        db.add(ch); db.commit()
        assert crud.verify_access_code(db, ch.id, 'wrong') is None
        assert len(ch.access_code_hash) == 64
        assert crud.verify_access_code(db, ch.id, 'ABC234') is not None
        assert ch.access_code_hash.startswith('pbkdf2_sha256$')
        assert crud.verify_access_code(db, ch.id, 'ABC234') is not None
        assert crud.hash_access_code('ABC234') != crud.hash_access_code('ABC234')


def test_auth_authorization_and_limit(client):
    c, _ = client
    parts = {'face': 1, 'body': 1, 'hair': 1}
    ch = c.post('/api/v1/characters', json={'parts_config': parts}).json()
    path = '/api/v1/characters/' + ch['character_id']
    assert c.put(path, json=parts).status_code == 401
    token = c.post('/api/v1/characters/auth', json={'character_id': ch['character_id'], 'access_code': ch['access_code']}).json()['token']
    assert c.put(path, json=parts, headers={'Authorization':'Bearer '+token}).status_code == 200
    other = create_access_token('CHAR-OTHER')
    assert c.put(path, json=parts, headers={'Authorization':'Bearer '+other}).status_code == 403
    for _ in range(settings.RATE_LIMIT_MAX_ATTEMPTS):
        assert c.post('/api/v1/characters/auth', json={'character_id': ch['character_id'], 'access_code': 'wrong'}).status_code == 401
    blocked = c.post('/api/v1/characters/auth', json={'character_id': ch['character_id'], 'access_code': ch['access_code']})
    assert blocked.status_code == 429 and int(blocked.headers['Retry-After']) > 0


def test_limiter_expiry(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(rate_limit, '_now', lambda: now[0])
    rate_limit._attempts.clear(); rate_limit._blocks.clear()
    for _ in range(settings.RATE_LIMIT_MAX_ATTEMPTS):
        rate_limit.record_failure('x')
    assert rate_limit.is_blocked('x')
    now[0] += 60 * settings.RATE_LIMIT_BLOCK_MINUTES
    assert not rate_limit.is_blocked('x')
    assert not rate_limit._attempts and not rate_limit._blocks


def test_cors(client):
    c, _ = client
    for origin, status in [('http://localhost:5173', 200), ('https://evil.example', 400)]:
        response = c.options('/api/v1/characters', headers={'Origin': origin, 'Access-Control-Request-Method': 'POST'})
        assert response.status_code == status
        assert (response.headers.get('access-control-allow-origin') == origin) == (status == 200)
