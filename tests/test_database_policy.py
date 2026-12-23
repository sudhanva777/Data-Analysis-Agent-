"""Check PostgreSQL settings and migration SQL without opening a network socket."""
import io
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from src.db.postgresql import SCHEMA_HEAD
from src.db.settings import database_url, connection_args


def test_encoded_credentials_and_verified_tls(monkeypatch):
    password = uuid4().hex + "@:/#%+"
    authority = "role:" + quote(password, safe="") + "@"
    monkeypatch.setenv("DATABASE_URL", "postgres://" + authority + "demo-pooler.example.neon.tech/test")
    monkeypatch.setenv("DIRECT_DATABASE_URL", "postgresql://" + authority + "demo.example.neon.tech/test")
    for migration in (False, True):
        url = database_url(migration=migration)
        assert url.drivername == "postgresql+psycopg2"
        assert url.password == password
        assert connection_args(url)["sslmode"] == "verify-full"
        assert connection_args(url)["sslrootcert"]
        assert connection_args(url)["connect_timeout"] == 5


@pytest.mark.parametrize("suffix", [
    "-invalid.example/test", "db..example/test", "db:65536/test", "db:0/test",
    "db/test?host=other", "db/test?service=other", "db/test?hostaddr=127.0.0.1",
    "db/test?dsn=other", "db.neon.tech/test?sslmode=disable", "db/test#fragment",
    "db/test?sslmode=require&sslmode=allow",
])
def test_invalid_settings_redacted(monkeypatch, suffix):
    marker = uuid4().hex
    monkeypatch.setenv("DATABASE_URL", "postgresql://role:" + marker + "@" + suffix)
    with pytest.raises(RuntimeError) as error:
        database_url()
    assert marker not in str(error.value)


def test_migration_chain_and_sql(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline.invalid/test")
    monkeypatch.setenv("DIRECT_DATABASE_URL", "")
    out = io.StringIO()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=out)
    scripts = ScriptDirectory.from_config(config)
    assert scripts.get_heads() == [SCHEMA_HEAD]
    command.upgrade(config, "head", sql=True)
    sql = out.getvalue().lower()
    assert "create table users" in sql and "create table auth_sessions" in sql
    assert "on delete cascade" in sql and "timestamp with time zone" in sql
    assert "create unique index ix_users_email_lower on users (lower(email))" in sql
    assert all(word not in sql for word in ("drop table", "truncate", "delete from users"))


def test_libpq_target_overrides_rejected(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline.invalid/test")
    monkeypatch.setenv("PGSERVICE", "unexpected")
    with pytest.raises(RuntimeError, match="PGSERVICE"):
        database_url()
