"""Opt-in smoke test. Creates one synthetic account in a dedicated test database."""
import argparse
import secrets
import sys
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable-test-database", action="store_true",
                        help="Confirm this is an authorized, migrated non-production database.")
    if not parser.parse_args().disposable_test_database:
        print("No writes performed. See DATABASE_SETUP.md before confirming the test target.")
        return 2
    stage = "read-only checks"
    try:
        import check_db
        if check_db.main():
            return 1
        from fastapi.testclient import TestClient
        from sqlalchemy import create_engine, select
        from sqlalchemy.pool import NullPool
        from api import app
        from src.auth.dependencies import COOKIE
        from src.db.postgresql import DATABASE_URL
        from src.db.settings import connection_args
        from src.models.user import User
        from src.services.auth import verify_password

        def require(ok):
            if not ok:
                raise RuntimeError("Verification failed")

        credentials = {"email": uuid4().hex + "@example.com", "password": secrets.token_urlsafe(24)}
        base = "https://qa.invalid"
        with TestClient(app, base_url=base, headers={"X-Session-Mode": "cookie"}) as client:
            stage = "readiness"
            require(client.get("/api/ready").status_code == 200)
            stage = "registration"
            form = dict(credentials, name="Synthetic QA")
            result = client.post("/api/auth/register", json=form)
            require(result.status_code == 201 and result.json()["token"] is None)
            cookie = result.headers.get("set-cookie", "").lower()
            require(all(flag in cookie for flag in ("httponly", "secure", "samesite=strict")))
            token = client.cookies[COOKIE]
            stage = "separate connection and password verification"
            engine = create_engine(DATABASE_URL, poolclass=NullPool, hide_parameters=True,
                                   connect_args=connection_args(DATABASE_URL))
            with engine.connect() as conn:
                uid, digest = conn.execute(select(User.id, User.password_hash)
                                           .where(User.email == credentials["email"])).one()
                require(verify_password(credentials["password"], digest))
            require(client.get("/api/auth/me").json()["id"] == str(uid))
            stage = "duplicate registration"
            form["email"] = form["email"].upper()
            require(client.post("/api/auth/register", json=form).status_code == 400)
            stage = "revocation"
            require(client.post("/api/auth/logout").status_code == 200 and COOKIE not in client.cookies)
            require(client.get("/api/auth/me", headers={"Authorization": "Bearer " + token}).status_code == 401)
            stage = "login"
            bad = dict(credentials, password=secrets.token_urlsafe(24))
            require(client.post("/api/auth/login", json=bad).status_code == 401)
            require(client.post("/api/auth/login", json=credentials).status_code == 200)
            require(client.get("/api/auth/me").json()["id"] == str(uid))
            require(client.post("/api/auth/logout").status_code == 200)
    except Exception as exc:
        print("Auth check failed at", stage, type(exc).__name__)
        return 1
    print("FastAPI test client passed registration, persistence, password, login and revocation checks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
