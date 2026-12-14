"""SQLite: отчёты, подписки, состояние отслеживаемых карточек."""
import json
import secrets
import sqlite3
import string
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

_conn: sqlite3.Connection | None = None
_lock = threading.Lock()
_ALPHABET = string.ascii_lowercase + string.digits
IN_PROGRESS = ("fetching", "analyzing")

SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    slug TEXT PRIMARY KEY, branch_id TEXT, status TEXT NOT NULL, progress TEXT NOT NULL DEFAULT '{}',
    data TEXT, error TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS reports_branch ON reports(branch_id, created_at);
CREATE TABLE IF NOT EXISTS subscriptions (
    chat_id INTEGER NOT NULL, branch_id TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (chat_id, branch_id));
CREATE TABLE IF NOT EXISTS branches (
    branch_id TEXT PRIMARY KEY, name TEXT, rating REAL, total INTEGER,
    last_review_date TEXT, last_checked_at TEXT, last_digest_at TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init(path: Path | str | None = None) -> None:
    global _conn
    path = Path(path) if path else config.DATA_DIR / "otzivometr.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        # лимит из настроек берётся только для новой базы; дальше главное — значение в базе
        _conn.execute("INSERT OR IGNORE INTO settings VALUES ('llm_calls_limit', ?)", (config.LLM_CALLS_LIMIT,))
        _conn.execute("INSERT OR IGNORE INTO settings VALUES ('llm_calls_used', 0)")


def _run(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    with _lock:
        return _conn.execute(sql, params).fetchall()


def _report(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    report = dict(row)
    report["progress"] = json.loads(report["progress"] or "{}")
    report["data"] = json.loads(report["data"]) if report["data"] else None
    return report


def create_report(branch_id: str | None) -> str:
    slug = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    _run("INSERT INTO reports (slug, branch_id, status, created_at) VALUES (?, ?, 'fetching', ?)",
         (slug, branch_id, now_iso()))
    return slug


def get_report(slug: str) -> dict | None:
    rows = _run("SELECT * FROM reports WHERE slug = ?", (slug,))
    return _report(rows[0] if rows else None)


def update_report(slug: str, **fields) -> None:
    for key in ("progress", "data"):
        if key in fields and fields[key] is not None:
            fields[key] = json.dumps(fields[key], ensure_ascii=False)
    sets = ", ".join(f"{k} = ?" for k in fields)
    _run(f"UPDATE reports SET {sets} WHERE slug = ?", (*fields.values(), slug))


def find_reusable_report(branch_id: str, max_age_hours: int) -> dict | None:
    """Готовый отчёт моложе max_age_hours или ещё строящийся (моложе 10 минут)."""
    now = datetime.now(timezone.utc)
    rows = _run(
        "SELECT * FROM reports WHERE branch_id = ? AND ((status = 'done' AND created_at > ?) "
        "OR (status IN ('fetching', 'analyzing') AND created_at > ?)) ORDER BY created_at DESC LIMIT 1",
        (branch_id, (now - timedelta(hours=max_age_hours)).isoformat(), (now - timedelta(minutes=10)).isoformat()))
    return _report(rows[0] if rows else None)


def fail_unfinished_reports() -> None:
    """После перезапуска процесса недостроенные отчёты уже никто не достроит."""
    _run("UPDATE reports SET status = 'error', error = 'internal' WHERE status IN ('fetching', 'analyzing')")


def count_reports_since(ts: str) -> int:
    return _run("SELECT COUNT(*) AS n FROM reports WHERE created_at > ?", (ts,))[0]["n"]


def subscribe(chat_id: int, branch_id: str) -> None:
    _run("INSERT OR IGNORE INTO subscriptions (chat_id, branch_id, created_at) VALUES (?, ?, ?)",
         (chat_id, branch_id, now_iso()))


def unsubscribe(chat_id: int, branch_id: str | None = None) -> None:
    if branch_id is None:
        _run("DELETE FROM subscriptions WHERE chat_id = ?", (chat_id,))
    else:
        _run("DELETE FROM subscriptions WHERE chat_id = ? AND branch_id = ?", (chat_id, branch_id))


def subscriptions_of(chat_id: int) -> list[str]:
    return [r["branch_id"] for r in _run("SELECT branch_id FROM subscriptions WHERE chat_id = ? ORDER BY created_at", (chat_id,))]


def subscribers_of(branch_id: str) -> list[int]:
    return [r["chat_id"] for r in _run("SELECT chat_id FROM subscriptions WHERE branch_id = ?", (branch_id,))]


def watched_branches() -> list[str]:
    return [r["branch_id"] for r in _run("SELECT DISTINCT branch_id FROM subscriptions")]


def get_branch(branch_id: str) -> dict | None:
    rows = _run("SELECT * FROM branches WHERE branch_id = ?", (branch_id,))
    return dict(rows[0]) if rows else None


def upsert_branch(branch_id: str, **fields) -> None:
    _run("INSERT OR IGNORE INTO branches (branch_id) VALUES (?)", (branch_id,))
    if fields:
        sets = ", ".join(f"{k} = ?" for k in fields)
        _run(f"UPDATE branches SET {sets} WHERE branch_id = ?", (*fields.values(), branch_id))


# --- пожизненный лимит обращений к ИИ ---

def llm_usage() -> dict:
    values = {row["key"]: row["value"] for row in _run("SELECT key, value FROM settings")}
    used, limit = values.get("llm_calls_used", 0), values.get("llm_calls_limit", 0)
    return {"used": used, "limit": limit, "left": max(limit - used, 0)}


def take_llm_call() -> bool:
    """Списывает одно обращение. False — лимит исчерпан, к модели идти нельзя."""
    if _conn is None:   # база не открыта (отдельные проверки модуля) — учёт не ведём
        return True
    with _lock:
        cursor = _conn.execute(
            "UPDATE settings SET value = value + 1 WHERE key = 'llm_calls_used' "
            "AND value < (SELECT value FROM settings WHERE key = 'llm_calls_limit')")
        return cursor.rowcount == 1


def set_llm_limit(limit: int) -> None:
    _run("UPDATE settings SET value = ? WHERE key = 'llm_calls_limit'", (max(int(limit), 0),))
