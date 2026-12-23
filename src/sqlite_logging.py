from contextlib import closing
import json
import sqlite3
from datetime import datetime, timezone

from src.workspace import member, directory

# History is fetched in batches. Keep the small chart and plan even if a table is too large.
MAX_REPLAY_BYTES = 64 * 1024


def path():
    return member("logs", "agent_logs.db")


def init_db():
    """Create logs directory and logs table if not present."""
    directory("logs").mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path(), timeout=10)) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                dataset_name TEXT,
                question TEXT,
                generated_code TEXT,
                result_summary TEXT,
                chart_path TEXT,
                answer TEXT,
                status TEXT,
                error_message TEXT,
                latency_ms REAL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analysis_results (
                log_id INTEGER PRIMARY KEY REFERENCES logs(id),
                payload TEXT NOT NULL
            )
        """)


def _replay_payload(result):
    if not result:
        return None
    small = {key: result.get(key) for key in ("chart_data", "analysis_plan")}
    for candidate in (dict(small, table=result.get("table")), small):
        try:
            raw = json.dumps(candidate, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            continue
        if len(raw.encode("utf-8")) <= MAX_REPLAY_BYTES:
            return raw
    return None


def log_interaction(
    dataset_name: str,
    question: str,
    generated_code: str | None,
    result_summary: str | None,
    chart_path: str | None,
    answer: str | None,
    status: str,
    error_message: str | None,
    latency_ms: float,
    replay: dict | None = None,
):
    """Insert a single interaction log row."""
    init_db()
    timestamp = datetime.now(timezone.utc).isoformat()
    payload = _replay_payload(replay)
    # Truncate result summary if too long
    if result_summary and len(result_summary) > 1000:
        result_summary = result_summary[:1000] + "... (truncated)"
    with closing(sqlite3.connect(path(), timeout=10)) as conn, conn:
        conn.execute("PRAGMA foreign_keys=ON")
        cursor = conn.execute(
            """
            INSERT INTO logs (
                timestamp, dataset_name, question, generated_code,
                result_summary, chart_path, answer, status, error_message, latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp,
                dataset_name,
                question,
                generated_code,
                result_summary,
                chart_path,
                answer,
                status,
                error_message,
                latency_ms,
            ),
        )
        if payload:
            conn.execute(
                "INSERT INTO analysis_results (log_id, payload) VALUES (?, ?)",
                (cursor.lastrowid, payload),
            )


def fetch_logs(limit: int = 50) -> list[dict]:
    """Fetch recent log rows ordered newest first."""
    init_db()
    with closing(sqlite3.connect(path(), timeout=10)) as conn, conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute(
            """SELECT l.*, r.payload FROM logs AS l
               LEFT JOIN analysis_results AS r ON r.log_id = l.id
               ORDER BY l.id DESC LIMIT ?""", (limit,)
        )
        logs = []
        for row in cursor:
            item = dict(row)
            payload = item.pop("payload")
            if payload:
                try:
                    replay = json.loads(payload)
                    if isinstance(replay, dict):
                        for key in ("table", "chart_data", "analysis_plan"):
                            item[key] = replay.get(key)
                except json.JSONDecodeError:
                    pass
            logs.append(item)
        return logs
