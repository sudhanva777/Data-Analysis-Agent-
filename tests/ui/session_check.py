"""Inspect only a newly registered synthetic account on disposable PostgreSQL."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func

from src.db.postgresql import DATABASE_URL, SessionLocal, check_ready
from src.models.user import AuthSession, User


def check():
    if os.getenv("QA_TEST_DB") != "1" or DATABASE_URL.host not in {"127.0.0.1", "localhost"}:
        raise RuntimeError("Requires a disposable local PostgreSQL database")
    task = json.load(sys.stdin)
    if task["action"] == "ready":
        check_ready()
        return
    uid = UUID(task["uid"])
    address = task["email"]
    synthetic = UUID(address.split("@", 1)[0])
    if synthetic.version != 4 or address != f"{synthetic}@example.com":
        raise ValueError("Synthetic account required")
    with SessionLocal() as db:
        account = db.query(User).filter(func.lower(User.email) == address).one()
        if account.id != uid or not account.password_hash.startswith("$2b$") or not account.is_active:
            raise ValueError("Expected one active bcrypt account")
        sessions = db.query(AuthSession).filter_by(user_id=uid)
        if task["action"] == "cleaned":
            if sessions.count():
                raise RuntimeError("Expired session was retained")
            return
        session = sessions.one()
        now = datetime.now(timezone.utc)
        if session.expires_at <= now:
            raise ValueError("Expected an active session")
        if task["action"] == "expire":
            session.expires_at = now - timedelta(minutes=1)
            db.commit()


if __name__ == "__main__":
    check()
