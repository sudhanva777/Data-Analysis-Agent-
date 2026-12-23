from datetime import datetime, timezone
from uuid import UUID
from fastapi import HTTPException, Request
from src.db.postgresql import SessionLocal
from src.models.user import AuthSession, User
from src.services.auth import decode_token

COOKIE = "insightflow_session"


def session_ids(request: Request):
    auth = request.headers.get("authorization")
    token = request.cookies.get(COOKIE)
    if auth is not None:
        scheme, _, value = auth.partition(" ")
        token = value if scheme.lower() == "bearer" else None
    elif token and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-session-mode") != "cookie":
            raise HTTPException(403, "Missing session header")
    payload = decode_token(token) if token and len(token) <= 4096 else None
    try:
        if payload:
            return UUID(payload["sub"]), UUID(payload["jti"])
    except (KeyError, ValueError, TypeError, AttributeError):
        pass
    raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})


def get_current_user(request: Request) -> User:
    uid, sid = session_ids(request)
    with SessionLocal() as db:
        user = (db.query(User).join(AuthSession).filter(
            User.id == uid, User.is_active.is_(True), AuthSession.id == sid,
            AuthSession.expires_at > datetime.now(timezone.utc)).first())
        if user is None:
            raise HTTPException(401, "Session expired", headers={"WWW-Authenticate": "Bearer"})
        return user
