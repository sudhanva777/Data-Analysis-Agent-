"""Read-only connectivity diagnostics. Never display configuration values or user records."""
import socket
import sys
import os


def main():
    stage = "configuration"
    try:
        from src.db.settings import database_url, is_neon
        if not os.getenv("DATABASE_URL", "").strip():
            print("Set DATABASE_URL in the backend .env or process environment. Check empty OS overrides.")
            return 1
        from src.db.postgresql import DATABASE_URL, engine, SCHEMA_HEAD
        from sqlalchemy import inspect, text, create_engine
        from sqlalchemy.pool import NullPool
        from src.db.settings import connection_args
        from src.models.user import Base
        direct = database_url(migration=True)
        for url in (DATABASE_URL, direct):
            if is_neon(url) and not (url.username and url.password):
                print("Use the Neon Connect URL including the role and encoded password.")
                return 1
        print("PostgreSQL URL parsed. Driver psycopg2. Pool mode", type(engine.pool).__name__)

        if DATABASE_URL.host:
            stage = "DNS lookup"
            socket.getaddrinfo(DATABASE_URL.host, DATABASE_URL.port or 5432)
            print("DNS lookup passed")
            stage = "TCP reachability"
            with socket.create_connection((DATABASE_URL.host, DATABASE_URL.port or 5432), timeout=5):
                print("TCP reachable")
        stage = "PostgreSQL connection and authentication"
        with engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            if conn.scalar(text("SELECT 1")) != 1:
                return 1
            print("PostgreSQL connection passed")
            stage = "TLS verification"
            # A proxy's server-side connection can use a different transport.
            encrypted = conn.connection.driver_connection.info.ssl_in_use
            print("TLS active" if encrypted else "TLS inactive")
            if is_neon(DATABASE_URL) and not encrypted:
                return 1
            if direct != DATABASE_URL:
                stage = "direct migration connection"
                migration = create_engine(direct, connect_args=connection_args(direct),
                                          hide_parameters=True, poolclass=NullPool)
                with migration.connect() as test:
                    test.execute(text("SET TRANSACTION READ ONLY"))
                    if is_neon(direct) and not test.connection.driver_connection.info.ssl_in_use:
                        return 1
                    identity = text("SELECT current_database(), current_schema()")
                    if test.execute(identity).one() != conn.execute(identity).one():
                        print("Migration database or schema differs")
                        return 1
                    print("Direct connection and schema selection passed")
            stage = "schema inspection"
            inspector = inspect(conn)
            valid = True
            for table in Base.metadata.sorted_tables:
                if not inspector.has_table(table.name):
                    print("Missing table", table.name)
                    valid = False
                    continue
                cols = {c["name"]: c for c in inspector.get_columns(table.name)}
                if set(cols) != set(table.columns.keys()):
                    print("Unexpected column set", table.name)
                    valid = False
                for c in table.columns:
                    if c.name not in cols or cols[c.name]["nullable"] != c.nullable or (
                        str(cols[c.name]["type"].compile(engine.dialect)) != str(c.type.compile(engine.dialect))
                    ):
                        print("Column mismatch", table.name, c.name)
                        valid = False
                    elif c.server_default is not None and (cols[c.name]["default"] or "").lower() not in (
                            "now()", "current_timestamp"):
                        print("Timestamp default mismatch", table.name, c.name)
                        valid = False
                if inspector.get_pk_constraint(table.name)["constrained_columns"] != ["id"]:
                    print("Unexpected primary key", table.name)
                    valid = False
                indexes = inspector.get_indexes(table.name)
                for ix in table.indexes:
                    if ix.name == "ix_users_email_lower":
                        if not any(i["name"] == ix.name and i["unique"] and
                                   i.get("expressions") in (["lower((email)::text)"], ["lower(email)"])
                                   and not i.get("dialect_options", {}).get("postgresql_where") for i in indexes):
                            print("Missing case-insensitive unique email index")
                            valid = False
                        continue
                    if not any(i["column_names"] == list(ix.columns.keys()) and i["unique"] == ix.unique
                               and not i.get("dialect_options", {}).get("postgresql_where") for i in indexes):
                        print("Missing expected index", ix.name)
                        valid = False
                if table.name == "auth_sessions" and not any(
                    f["constrained_columns"] == ["user_id"] and f["referred_table"] == "users"
                    and f["referred_columns"] == ["id"] and f["options"].get("ondelete") == "CASCADE"
                    and f["referred_schema"] in (None, inspector.default_schema_name)
                    for f in inspector.get_foreign_keys(table.name)
                ):
                    print("Session relationship missing")
                    valid = False
            if not inspector.has_table("alembic_version") or conn.scalars(
                text("SELECT version_num FROM alembic_version")).all() != [SCHEMA_HEAD]:
                print("Migration revision missing or unexpected")
                valid = False
            print("Schema checks passed" if valid else "Review schema before migration")
            return 0 if valid else 2
    except Exception as exc:
        print("Failed at", stage, type(exc).__name__)
        if stage == "configuration":
            print("Check database URLs, matching branch and database, encoded credentials and TLS options.")
        elif isinstance(exc, socket.gaierror):
            print("Compare the endpoint with Neon Connect and check local DNS or VPN policy.")
        elif isinstance(exc, PermissionError):
            print("Network access denied by the operating system or execution policy.")
        else:
            print("See DATABASE_SETUP.md for the next check at this stage.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
