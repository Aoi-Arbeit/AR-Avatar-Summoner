import hashlib
import hmac
import secrets
import string
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session
from . import models, schemas
from .auth import create_access_token

ACCESS_CODE_CHARS = string.ascii_uppercase + string.digits
ACCESS_CODE_CHARS = ACCESS_CODE_CHARS.translate(str.maketrans('', '', '01OI'))
_PBKDF2_ITERATIONS = 600_000


def hash_access_code(code: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', code.encode(), bytes.fromhex(salt), _PBKDF2_ITERATIONS).hex()
    return f'pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest}'


def generate_access_code(length: int = 6) -> str:
    return "".join(secrets.choice(ACCESS_CODE_CHARS) for _ in range(length))


def generate_character_id() -> str:
    import uuid
    return f"CHAR-{uuid.uuid4().hex[:8].upper()}"


def create_character(db: Session, char_in: schemas.CharacterCreate) -> models.Character:
    access_code = generate_access_code()
    character_id = generate_character_id()

    db_character = models.Character(
        id=character_id,
        name=char_in.name or "NoName",
        access_code_hash=hash_access_code(access_code),
        parts_config=char_in.parts_config.model_dump(),
        agent_persona=char_in.agent_persona.model_dump(exclude_none=True) if char_in.agent_persona else None,
    )
    db.add(db_character)
    db.commit()
    db.refresh(db_character)

    return db_character, access_code


def get_character_by_id(db: Session, character_id: str) -> Optional[models.Character]:
    return db.query(models.Character).filter(models.Character.id == character_id).first()


def verify_access_code(db: Session, character_id: str, access_code: str) -> Optional[models.Character]:
    character = get_character_by_id(db, character_id)
    if not character:
        return None
    stored = character.access_code_hash or ''
    try:
        if stored.startswith('pbkdf2_sha256$'):
            _, iterations, salt, digest = stored.split('$')
            count = int(iterations)
            if not 1 <= count <= 1_000_000 or len(salt) != 32 or len(digest) != 64:
                return None
            actual = hashlib.pbkdf2_hmac('sha256', access_code.encode(), bytes.fromhex(salt), count).hex()
            return character if hmac.compare_digest(actual, digest) else None
        # The original database stores unsalted SHA-256 hex digests.
        if len(stored) == 64 and hmac.compare_digest(hashlib.sha256(access_code.encode()).hexdigest(), stored):
            character.access_code_hash = hash_access_code(access_code)
            db.commit()
            return character
    except (ValueError, TypeError):
        return None
    return None


def create_jwt_token(character_id: str) -> str:
    return create_access_token(subject=character_id)


def update_character_parts(db: Session, character_id: str, parts_config: dict) -> Optional[models.Character]:
    character = get_character_by_id(db, character_id)
    if not character:
        return None
    character.parts_config = parts_config
    db.commit()
    db.refresh(character)
    return character


def update_agent_persona(db: Session, character_id: str, persona: dict) -> Optional[models.Character]:
    character = get_character_by_id(db, character_id)
    if not character:
        return None
    character.agent_persona = persona
    db.commit()
    db.refresh(character)
    return character


def update_memory_summary(db: Session, character_id: str, summary: str) -> Optional[models.Character]:
    character = get_character_by_id(db, character_id)
    if not character:
        return None
    character.memory_summary = summary
    db.commit()
    db.refresh(character)
    return character


# 新規: AI Agent 開発用 CRUD メソッド
def create_agent_development_record(
    db: Session,
    character_id: str,
    task_type: str,
    status: str = "in_progress",
    details: Optional[dict] = None
) -> models.Character:
    """AI Agent開発タスクを記録する（開発用）"""
    character = get_character_by_id(db, character_id)
    if not character:
        return None

    if character.agent_persona is None:
        character.agent_persona = {}

    if "development_tasks" not in character.agent_persona:
        character.agent_persona["development_tasks"] = []

    task_record = {
        "task_type": task_type,
        "status": status,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "details": details or {}
    }

    character.agent_persona["development_tasks"].append(task_record)

    db.commit()
    db.refresh(character)
    return character


def get_agent_development_tasks(db: Session, character_id: str) -> Optional[dict]:
    """キャラクターのAI Agent開発タスク一覧を取得"""
    character = get_character_by_id(db, character_id)
    if not character or not character.agent_persona:
        return None

    return character.agent_persona.get("development_tasks", [])


def update_agent_development_task(
    db: Session,
    character_id: str,
    task_type: str,
    new_status: str,
    details: Optional[dict] = None
) -> Optional[models.Character]:
    """AI Agent開発タスクのステータスを更新"""
    character = get_character_by_id(db, character_id)
    if not character or not character.agent_persona:
        return None

    tasks = character.agent_persona.get("development_tasks", [])
    for task in tasks:
        if task.get("task_type") == task_type:
            task["status"] = new_status
            if details:
                task["details"].update(details)
            break
    else:
        task_record = {
            "task_type": task_type,
            "status": new_status,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "details": details or {}
        }
        tasks.append(task_record)

    db.commit()
    db.refresh(character)
    return character


def get_agent_persona(db: Session, character_id: str) -> Optional[dict]:
    """キャラクターのAI Agent personaを取得"""
    character = get_character_by_id(db, character_id)
    if not character:
        return None
    return character.agent_persona or {}


def update_agent_persona(db: Session, character_id: str, persona: dict) -> Optional[models.Character]:
    """キャラクターのAI Agent personaを更新"""
    character = get_character_by_id(db, character_id)
    if not character:
        return None
    character.agent_persona = persona
    db.commit()
    db.refresh(character)
    return character


def update_memory_summary(db: Session, character_id: str, summary: str) -> Optional[models.Character]:
    """キャラクターのメモリ要約を更新"""
    character = get_character_by_id(db, character_id)
    if not character:
        return None
    character.memory_summary = summary
    db.commit()
    db.refresh(character)
    return character
