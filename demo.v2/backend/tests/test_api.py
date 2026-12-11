import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("TURNSTILE_ENABLED", "false")
os.environ.setdefault("REDIS_URL", "")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db as dbm  # noqa: E402
from app.main import create_app  # noqa: E402
from app.ratelimit import MemoryStore, set_store  # noqa: E402

PC = {"face": 1, "body": 3, "hair": 8, "accessories": [4, 5], "scale": 1.0,
      "colors": {"hair_color": "#3b2f2f", "eye_color": "#6AA8FF", "top_color": "#9FD8FF"}}


@pytest.fixture()
def client():
    dbm.init_engine("sqlite://")
    set_store(MemoryStore())
    with TestClient(create_app()) as c:
        yield c


def create(c, **kw):
    body = {"name": "  マイキャラ1号\u0007 ", "turnstile_token": "x", "parts_config": PC}
    body.update(kw)
    return c.post("/api/v1/characters", json=body)


def test_presets(client):
    r = client.get("/api/v1/presets")
    assert r.status_code == 200
    j = r.json()
    assert j["style_order"] == ["real", "chibi"] and j["default_style"] == "real"
    real, chibi = j["styles"]["real"], j["styles"]["chibi"]
    assert real["base_rig_url"].endswith("real/base_rig.glb") and real["render"] == "pbr"
    assert chibi["base_rig_url"].endswith("chibi/base_rig.glb") and chibi["render"] == "toon"
    assert {p["id"] for p in real["categories"]["accessories_head"]} >= {0, 4}
    assert chibi["default_parts"]["face"] in {p["id"] for p in chibi["categories"]["face"]}


def test_style_parts(client):
    # saved data without "style" is semi-real; chibi parts are only valid with style=chibi
    assert create(client).status_code == 201
    chibi = {"style": "chibi", "face": 101, "body": 104, "hair": 108, "accessories": [0, 0], "scale": 1.0, "colors": {}}
    assert create(client, parts_config=chibi).status_code == 201
    assert create(client, parts_config=dict(chibi, style="real")).status_code == 400
    assert create(client, parts_config=dict(PC, style="chibi")).status_code == 400
    assert create(client, parts_config=dict(chibi, style="anime")).status_code == 400
    # added chibi parts (face 102 / one-piece 105 / short 109 / accessories 110-113)
    more = dict(chibi, face=102, body=105, hair=109, accessories=[111, 113])
    assert create(client, parts_config=more).status_code == 201
    assert create(client, parts_config=dict(PC, accessories=[110, 0])).status_code == 400


def test_create_auth_get_put_delete(client):
    r = create(client)
    assert r.status_code == 201, r.text
    j = r.json()
    cid, code = j["character_id"], j["access_code"]
    assert cid.startswith("CHAR-") and len(cid) == 11
    assert len(code) == 6 and all(ch in "23456789ABCDEFGHJKLMNPQRSTUVWXYZ" for ch in code)
    assert j["qr_payload"].endswith(f"/ar#id={cid}&code={code}")
    assert j["expires_in"] == 86400
    # stored hash is argon2id, never plain
    with dbm.session_factory()() as s:
        row = s.get(dbm.Character, cid)
        assert row.access_code_hash.startswith("$argon2id$") and code not in row.access_code_hash
        assert row.name == "マイキャラ1号"
        assert row.parts_config["colors"]["hair_color"] == "#3B2F2F"
        assert row.parts_config["colors"]["skin_color"] is None
    # auth with sloppy input (spaces / lowercase) is normalised
    r = client.post("/api/v1/characters/auth", json={"character_id": f" {cid.lower()} ", "access_code": code.lower()})
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get(f"/api/v1/characters/{cid}", headers=h).json()["parts_config"]["hair"] == 8
    pc2 = dict(PC, hair=9, accessories=[0, 7])
    r = client.put(f"/api/v1/characters/{cid}", headers=h, json={"name": "改名", "parts_config": pc2})
    assert r.status_code == 200 and r.json()["name"] == "改名" and r.json()["parts_config"]["hair"] == 9
    # token of a different character -> 403
    other = create(client).json()
    r = client.get(f"/api/v1/characters/{cid}", headers={"Authorization": f"Bearer {other['token']}"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN_RESOURCE"
    assert client.delete(f"/api/v1/characters/{cid}", headers=h).status_code == 204
    assert client.get(f"/api/v1/characters/{cid}", headers=h).status_code == 404


def test_validation(client):
    bad = [
        dict(PC, unknown=1),
        dict(PC, face=99),
        dict(PC, scale=2.5),
        dict(PC, accessories=[4]),
        dict(PC, accessories=[5, 4]),
        dict(PC, colors={"hair_color": "red"}),
        dict(PC, colors={"lip_color": "#FFFFFF"}),
    ]
    for pc in bad:
        r = create(client, parts_config=pc)
        assert r.status_code == 400, pc
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert create(client, name="x" * 51).status_code == 400


def test_auth_rate_limits(client):
    cid = create(client).json()["character_id"]
    for i in range(4):
        r = client.post("/api/v1/characters/auth", json={"character_id": cid, "access_code": "AAAAAA"})
        assert r.status_code == 401
    r = client.post("/api/v1/characters/auth", json={"character_id": cid, "access_code": "AAAAAA"})
    assert r.status_code == 429 and r.json()["error"]["retry_after"] == 900
    # still blocked even with the right code
    r = client.post("/api/v1/characters/auth", json={"character_id": cid, "access_code": "AAAAAA"})
    assert r.status_code == 429


def test_per_character_lock(client, monkeypatch):
    j = create(client).json()
    cid = j["character_id"]
    ips = iter(f"10.0.0.{i}" for i in range(100))
    from app.routers import characters as ch
    monkeypatch.setattr(ch, "client_ip", lambda req: next(ips))
    codes = []
    for _ in range(9):
        codes.append(client.post("/api/v1/characters/auth", json={"character_id": cid, "access_code": "AAAAAA"}).status_code)
    assert codes == [401] * 9
    assert client.post("/api/v1/characters/auth", json={"character_id": cid, "access_code": "AAAAAA"}).status_code == 429
    # correct code from a fresh IP is also locked for this character
    assert client.post("/api/v1/characters/auth", json={"character_id": cid, "access_code": j["access_code"]}).status_code == 429


def test_create_rate_limit(client):
    for _ in range(10):
        assert create(client).status_code == 201
    r = create(client)
    assert r.status_code == 429 and r.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


def test_expired(client):
    j = create(client).json()
    cid = j["character_id"]
    with dbm.session_factory()() as s:
        row = s.get(dbm.Character, cid)
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        s.commit()
    r = client.post("/api/v1/characters/auth", json={"character_id": cid, "access_code": j["access_code"]})
    assert r.status_code == 410 and r.json()["error"]["code"] == "CHARACTER_EXPIRED"
    r = client.get(f"/api/v1/characters/{cid}", headers={"Authorization": f"Bearer {j['token']}"})
    assert r.status_code == 410


def test_bad_token(client):
    cid = create(client).json()["character_id"]
    r = client.get(f"/api/v1/characters/{cid}", headers={"Authorization": "Bearer abc"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_EXPIRED"
    r = client.post("/api/v1/characters/auth", json={"character_id": "CHAR-ZZZZZZ", "access_code": "ABCDEF"})
    assert r.status_code == 401
