"""
Подключение к SQLite, WAL, миграции.

Одно соединение на поток (thread-local). WAL обеспечивает чтение без
блокировки записи.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Optional

_log = logging.getLogger(__name__)

_SCHEMA_VERSION = 2
_WAL_TIMEOUT_MS = 5000
_HEARTBEAT_INTERVAL_S = 5.0
_HEARTBEAT_DEAD_S = 30.0


# ---------------------------------------------------------------------------
# Путь к данным
# ---------------------------------------------------------------------------

def default_data_dir(portable_root: Optional[Path] = None) -> Path:
    """
    portable_root задан -> <portable_root>/data
    иначе               -> %APPDATA%\\PingChecker (Windows)
                           ~/.local/share/PingChecker (Linux)
    """
    if portable_root is not None:
        return portable_root / "data"
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA",
                                   Path.home() / "AppData" / "Roaming"))
    else:
        base = Path.home() / ".local" / "share"
    return base / "PingChecker"


# ---------------------------------------------------------------------------
# Миграции
# ---------------------------------------------------------------------------

_MIGRATIONS: dict[int, str] = {
    1: """
    CREATE TABLE IF NOT EXISTS runs (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at      REAL    NOT NULL,
        finished_at     REAL,
        host_count      INTEGER NOT NULL DEFAULT 0,
        params_json     TEXT    NOT NULL,
        pid             INTEGER NOT NULL,
        process_started REAL    NOT NULL,
        heartbeat       REAL    NOT NULL,
        interrupted     INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS host_results (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        host_raw    TEXT    NOT NULL,
        resolved_ip TEXT,
        status      TEXT    NOT NULL,
        sent        INTEGER NOT NULL DEFAULT 0,
        received    INTEGER NOT NULL DEFAULT 0,
        rtt_min_ms  REAL,
        rtt_avg_ms  REAL,
        rtt_max_ms  REAL,
        jitter_ms   REAL,
        rtt_last_ms REAL,
        error       TEXT,
        detail_blob BLOB
    );

    CREATE INDEX IF NOT EXISTS idx_host_results_run ON host_results(run_id);

    PRAGMA user_version = 1;
    """,
    2: """
    ALTER TABLE runs ADD COLUMN config_json TEXT;
    PRAGMA user_version = 2;
    """,
}


def _apply_migrations(conn: sqlite3.Connection, from_version: int) -> None:
    for v in sorted(_MIGRATIONS):
        if v > from_version:
            _log.info("applying DB migration %d", v)
            conn.executescript(_MIGRATIONS[v])
    conn.commit()


# ---------------------------------------------------------------------------
# База данных
# ---------------------------------------------------------------------------

class Database:
    """
    Управляет файлом БД: создание, миграции, WAL, thread-local соединения.

    Если каталог недоступен для записи, БД помечается unavailable=True
    и все операции репозитория становятся безопасными пустыми.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self.unavailable = False
        self._local = threading.local()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = self._open()
            self._local.conn = conn
            self._migrate(conn)
        except Exception as e:
            _log.warning("DB unavailable: %s", e)
            self.unavailable = True

    @property
    def path(self) -> Path:
        return self._path

    def conn(self) -> Optional[sqlite3.Connection]:
        if self.unavailable:
            return None
        c = getattr(self._local, "conn", None)
        if c is None:
            c = self._open()
            self._local.conn = c
        return c

    def close(self) -> None:
        c = getattr(self._local, "conn", None)
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
            self._local.conn = None

    # ------------------------------------------------------------------
    def _open(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self._path),
                            timeout=_WAL_TIMEOUT_MS / 1000,
                            check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute(f"PRAGMA busy_timeout={_WAL_TIMEOUT_MS}")
        return c

    def _migrate(self, conn: sqlite3.Connection) -> None:
        v = conn.execute("PRAGMA user_version").fetchone()[0]
        if v < _SCHEMA_VERSION:
            _apply_migrations(conn, v)

    # ------------------------------------------------------------------
    def execute(self, sql: str, params=()) -> sqlite3.Cursor:
        return self.conn().execute(sql, params)

    def executemany(self, sql: str, seq) -> None:
        self.conn().executemany(sql, seq)

    def commit(self) -> None:
        self.conn().commit()

    # ------------------------------------------------------------------
    def db_size_mb(self) -> float:
        """Размер файла БД на диске (после DELETE не уменьшается)."""
        try:
            return self._path.stat().st_size / (1024 * 1024)
        except OSError:
            return 0.0

    def used_mb(self) -> float:
        """Объём реально занятых данных (без свободных страниц)."""
        c = self.conn()
        if c is None:
            return 0.0
        pages = c.execute("PRAGMA page_count").fetchone()[0]
        free = c.execute("PRAGMA freelist_count").fetchone()[0]
        size = c.execute("PRAGMA page_size").fetchone()[0]
        return (pages - free) * size / (1024 * 1024)