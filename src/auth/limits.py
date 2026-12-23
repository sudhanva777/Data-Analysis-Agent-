"""Short fixed windows shared by workers on the same persistent logs volume."""
import hashlib
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from fastapi import HTTPException, Request


def throttle(request: Request):
    # Uvicorn resolves forwarded addresses only for explicitly trusted proxy peers.
    # Never parse the client's forwarding headers here.
    address = request.client.host if request.client else "unknown"
    endpoint = request.url.path.rsplit("/", 1)[-1]
    identity = hashlib.sha256(f"{endpoint}/{address}".encode()).hexdigest()
    now = int(time.time())
    window = 60
    maximum = 15 if endpoint == "register" else 30
    db = Path("logs", "auth_limits.sqlite3")
    try:
        db.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(db, timeout=3)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS limits (identity TEXT PRIMARY KEY, until_ts INTEGER, hits INTEGER)")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_limits_expiry ON limits(until_ts)")
            conn.execute("DELETE FROM limits WHERE until_ts <= ?", (now,))
            conn.execute("""INSERT INTO limits VALUES (?, ?, 1)
                            ON CONFLICT(identity) DO UPDATE SET hits=hits+1""", (identity, now + window))
            until, hits = conn.execute("SELECT until_ts, hits FROM limits WHERE identity=?", (identity,)).fetchone()
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Authentication temporarily unavailable") from exc
    if hits > maximum:
        raise HTTPException(429, "Too many attempts. Please wait a minute.", headers={"Retry-After":str(max(1,until-now))})
