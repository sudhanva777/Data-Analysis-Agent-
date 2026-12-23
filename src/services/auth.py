from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import bcrypt
from jose import jwt
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.db.postgresql import SessionLocal
from src.models.user import User, AuthSession
from src.schemas.auth import AuthResponse, Token, UserResponse

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7


def get_secret_key() -> str:
    import os
    key = os.environ.get("JWT_SECRET_KEY", "").strip()
    if len(key.encode()) < 32 or len(set(key)) < 10 or key.startswith("replace-"):
        raise RuntimeError("Set a random JWT_SECRET_KEY of at least 32 bytes")
    return key


def hash_password(password: str) -> str:
    pwd_bytes = password.encode("utf-8")
    if len(pwd_bytes) > 72:
        raise ValueError("Password must not exceed 72 bytes")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    if expires_delta is not None:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, get_secret_key(), algorithm=ALGORITHM)
    return encoded_jwt


def decode_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, get_secret_key(), algorithms=[ALGORITHM], options={"require_exp": True, "require_sub": True})
        if type(payload["exp"]) is not int or payload["exp"] <= datetime.now(timezone.utc).timestamp():
            return None
        return payload
    except (jwt.JWTError, ValueError, TypeError, OverflowError):
        return None


def cleanup_expired(db):
    # Scope deletion strictly to expired session records. Commit with session creation.
    return db.query(AuthSession).filter(AuthSession.expires_at <= datetime.now(timezone.utc)).delete(
        synchronize_session=False)


def issue_session(db: Session, user: User) -> AuthResponse:
    lifetime = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    cleanup_expired(db)
    sid = uuid4()
    db.add(AuthSession(id=sid, user_id=user.id, expires_at=datetime.now(timezone.utc) + lifetime))
    token = create_access_token({"sub": str(user.id), "jti": str(sid)}, lifetime)
    result = AuthResponse(success=True, user=UserResponse.model_validate(user),
                          token=Token(access_token=token, expires_in=int(lifetime.total_seconds())))
    db.commit()
    return result


def register_user(name: str, email: str, password: str) -> AuthResponse:
    duplicate = AuthResponse(success=False, error="An account with this email already exists")
    with SessionLocal() as db:
        address = email.strip().lower()
        if db.query(User.id).filter(func.lower(User.email) == address).first():
            return duplicate
        user = User(name=name.strip(), email=address, password_hash=hash_password(password))
        db.add(user)
        try:
            db.flush()
            return issue_session(db, user)
        except IntegrityError as exc:
            db.rollback()
            if getattr(exc.orig, "pgcode", None) == "23505" and db.query(User.id).filter(
                func.lower(User.email) == address
            ).first():
                return duplicate
            raise


_DUMMY_HASH = hash_password(str(uuid4()))


def authenticate_user(email: str, password: str) -> AuthResponse:
    with SessionLocal() as db:
        matches = db.query(User).filter(func.lower(User.email) == email.lower().strip()).limit(2).all()
        user = matches[0] if len(matches) == 1 else None
        valid = verify_password(password, user.password_hash if user else _DUMMY_HASH)
        if not valid or not user or not user.is_active:
            return AuthResponse(success=False, error="Invalid email or password")
        return issue_session(db, user)
