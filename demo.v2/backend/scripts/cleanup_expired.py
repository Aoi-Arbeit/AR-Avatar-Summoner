"""Daily batch: physically delete expired characters (spec 4.1).

Run e.g. from cron:  python -m scripts.cleanup_expired
"""
from datetime import datetime, timezone

from sqlalchemy import delete

from app.db import Character, init_engine, session_factory


def main():
    init_engine()
    with session_factory()() as s:
        res = s.execute(delete(Character).where(Character.expires_at <= datetime.now(timezone.utc)))
        s.commit()
        print(f"deleted {res.rowcount} expired characters")


if __name__ == "__main__":
    main()
