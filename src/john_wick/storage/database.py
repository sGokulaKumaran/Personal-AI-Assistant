"""Thread-safe SQLite database manager running in WAL mode."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from john_wick.config import AppSettings, deserialize_settings, serialize_settings


class DatabaseManager:
    """Manages SQLite connections, schema migrations, and app_settings persistence."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._closed = False
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message TEXT NOT NULL,
                    due_at_utc TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL,
                    recurrence TEXT NOT NULL DEFAULT 'once',
                    status TEXT NOT NULL DEFAULT 'pending',
                    mode TEXT NOT NULL DEFAULT 'relative',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    fired_at_utc TEXT
                );
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_reminders_status_due
                ON reminders(status, due_at_utc);
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp_utc TEXT NOT NULL,
                    input_summary TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    latency_ms INTEGER NOT NULL,
                    tool_name TEXT NOT NULL,
                    gate_decision TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT ''
                );
                """
            )
            self._conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def load_settings(self) -> AppSettings:
        with self._lock:
            row = self._conn.execute(
                "SELECT value_json FROM app_settings WHERE key = 'main'"
            ).fetchone()
            if not row:
                return AppSettings()
            return deserialize_settings(row["value_json"])

    def save_settings(self, settings: AppSettings) -> None:
        from datetime import datetime, timezone

        now_iso = datetime.now(timezone.utc).isoformat()
        payload = serialize_settings(settings)
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO app_settings(key, value_json, updated_at_utc)
                VALUES('main', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (payload, now_iso),
            )

    @property
    def is_closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._conn.close()
