"""Run only against a disposable, migrated local database."""
import os
from datetime import timedelta
from uuid import uuid4
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from api import app
from src.auth.dependencies import COOKIE
from src.db.postgresql import SessionLocal, DATABASE_URL
from src.models.user import User
from src.services.auth import create_access_token, decode_token, verify_password


def test_denied_and_sanitized():
    client = TestClient(app)
    for path in ("/api/auth/me", "/api/history", "/datasets", "/api/datasets", "/outputs/test.png"):
        assert client.get(path).status_code == 401
    for path in ("/api/query", "/upload", "/api/export/pdf"):
        assert client.post(path).status_code == 401
    for data in ({}, {"name": "  ", "password": "hidden", "email": "bad"},
                 {"name": "Valid", "password": "🍐"*19, "email": "valid@example.com"}):
        result = client.post("/api/auth/register", json=data)
        assert result.status_code == 422 and "hidden" not in result.text and '"input"' not in result.text
    with patch("api.check_ready", side_effect=OperationalError(None, None, Exception("private"))):
        assert client.get("/api/health").status_code == 200
        r = client.get("/api/ready")
        assert r.status_code == 503 and "private" not in r.text
    assert decode_token(create_access_token({"sub": str(uuid4())}, timedelta(minutes=-1))) is None


@pytest.mark.skipif(os.getenv("QA_TEST_DB") != "1" or DATABASE_URL.host not in ("localhost", "127.0.0.1"),
                    reason="Requires disposable local PostgreSQL")
def test_browser_session_and_token_revocation():
    data = dict(name="Test User", email=uuid4().hex+"@example.com", password=uuid4().hex)
    client = TestClient(app, base_url="https://example.org", headers={"X-Session-Mode": "cookie"})
    assert client.get("/api/ready").status_code == 200
    result = client.post("/api/auth/register", json=data)
    assert result.status_code == 201 and result.json()["token"] is None
    assert all(s in result.headers["set-cookie"].lower() for s in ("httponly", "secure", "samesite=strict"))
    token = client.cookies[COOKIE]
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=data["email"]).one()
        assert user.password_hash != data["password"] and verify_password(data["password"], user.password_hash)
    assert client.get("/api/auth/me").json()["email"] == data["email"]
    assert client.get("/api/datasets").status_code == 200
    other = TestClient(app, base_url="https://example.org")
    other.cookies.set(COOKIE, token)
    assert other.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout").status_code == 200
    assert COOKIE not in client.cookies
    assert other.get("/api/auth/me").status_code == 401
    assert client.get("/api/datasets").status_code == 401
    bearer = TestClient(app)
    login = bearer.post("/auth/login", json={"email": data["email"], "password": data["password"]})
    bearer.headers["Authorization"] = "Bearer " + login.json()["token"]["access_token"]
    assert bearer.get("/api/auth/me").status_code == 200
    assert bearer.post("/api/auth/logout").status_code == 200
    assert bearer.get("/auth/me").status_code == 401


@pytest.mark.skipif(os.getenv("QA_TEST_DB") != "1" or DATABASE_URL.host not in ("localhost", "127.0.0.1"),
                    reason="Requires disposable local PostgreSQL")
def test_duplicate_race_and_disabled_user():
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import create_engine, select
    from sqlalchemy.pool import NullPool
    from src.models.user import AuthSession
    from src.db.settings import connection_args

    email = uuid4().hex + "@example.com"
    password = uuid4().hex

    def register(address):
        with TestClient(app) as client:
            return client.post("/api/auth/register", json={
                "email": address, "password": password, "name": "Concurrent Signup"
            })

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(register, (email, email.upper())))
    assert sorted(r.status_code for r in responses) == [201, 400]
    signup = next(r.json() for r in responses if r.status_code == 201)
    # A new physical connection checks both committed records independently.
    engine = create_engine(DATABASE_URL, poolclass=NullPool, hide_parameters=True,
                           connect_args=connection_args(DATABASE_URL))
    with engine.connect() as conn:
        uid = conn.scalars(select(User.id).where(User.email == email)).one()
        assert str(uid) == signup["user"]["id"]
        assert conn.scalars(select(AuthSession.id).where(AuthSession.user_id == uid)).one()
    with SessionLocal() as db:
        db.get(User, uid).is_active = False
        db.commit()
    with TestClient(app) as client:
        token = signup["token"]["access_token"]
        assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + token}).status_code == 401
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 401 and login.json()["detail"] == "Invalid email or password"
