"""SQLite connection management and schema initialisation."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

_SCHEMA_FILE = Path(__file__).with_name("schema.sql")


class Database:
    """Owns the single SQLite connection for the app's lifetime."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._conn: Optional[sqlite3.Connection] = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected; call connect() first.")
        return self._conn

    def connect(self) -> sqlite3.Connection:
        log.info("Opening database at %s", self._path)
        # check_same_thread=False: Flet may dispatch UI callbacks from worker threads.
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        return self._conn

    def initialize(self) -> None:
        sql = _SCHEMA_FILE.read_text(encoding="utf-8")
        with self.conn:
            self.conn.executescript(sql)
        log.info("Schema ready (%d tables)", self._table_count())

    def _table_count(self) -> int:
        cur = self.conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
        )
        return int(cur.fetchone()[0])

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            log.info("Database connection closed")
