import os
import re
from ipaddress import IPv6Address
import certifi
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ENV_FILE, override=False, interpolate=False)


def is_neon(url):
    return url.host.lower().endswith(".neon.tech")


def connection_args(url):
    """Apply the same transport policy to FastAPI, check_db and Alembic."""
    args = {"connect_timeout": 5}
    if is_neon(url):
        args.update(sslmode="verify-full",
                    sslrootcert=url.query.get("sslrootcert") or os.getenv("PGSSLROOTCERT") or certifi.where())
    return args


def valid_host(host):
    if not host or len(host) > 253:
        return False
    if ":" in host:
        try:
            IPv6Address(host)
            return True
        except ValueError:
            return False
    return all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label, re.I | re.ASCII)
               for label in host.split("."))


def database_url(*, migration=False):
    runtime = os.getenv("DATABASE_URL", "").strip()
    raw = (os.getenv("DIRECT_DATABASE_URL", "").strip() if migration else "") or runtime
    if not raw:
        raise RuntimeError("Set DATABASE_URL in the project .env or process environment")
    if os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE"):
        raise RuntimeError("Remove PGHOSTADDR and PGSERVICE overrides for explicit database URLs")
    if re.search(r"[\s#]|%(?![0-9a-fA-F]{2})", raw):
        raise RuntimeError("Percent-encode special characters in the PostgreSQL URL")
    try:
        url = make_url(raw)
    except (ArgumentError, ValueError):
        raise RuntimeError("Missing or invalid PostgreSQL URL") from None
    if url.drivername not in ("postgres", "postgresql", "postgresql+psycopg2") or not url.database:
        raise RuntimeError("Expected PostgreSQL URL with database name")
    if not valid_host(url.host) or not 1 <= (url.port if url.port is not None else 5432) <= 65535:
        raise RuntimeError("Expected a valid PostgreSQL hostname and port")
    if any(k.lower() in ("host","hostaddr","port","dbname","database","service","user","password","dsn")
           or not isinstance(v, str) for k, v in url.query.items()):
        raise RuntimeError("Provide a single host and database in the URL authority and path")
    if "/" in url.database or "@" in url.database or "=" in url.database:
        raise RuntimeError("Check database name and percent-encode credentials")
    url = url.set(drivername="postgresql+psycopg2", host=url.host.lower())
    if migration and raw != runtime:
        app = database_url()
        def endpoint(item):
            return re.sub(r"^([^.]+)-pooler\.", r"\1.", item.host) if is_neon(item) else item.host
        if (url.database, endpoint(url), url.port or 5432) != (app.database, endpoint(app), app.port or 5432):
            raise RuntimeError("Migration URL must match the application endpoint and database")
    if is_neon(url):
        if url.query.get("sslmode", "require") not in ("require", "verify-ca", "verify-full"):
            raise RuntimeError("Neon requires TLS")
        url = url.update_query_dict({"sslmode": "require"}, append=False) if "sslmode" not in url.query else url
    return url
