"""Key/value store for UI preferences (dashboard layout, etc.)."""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any, Optional

log = logging.getLogger(__name__)


class PreferencesRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self._conn.execute(
            "SELECT value FROM preferences WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default

    def set(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO preferences (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_json(self, key: str, default: Any = None) -> Any:
        raw = self.get(key)
        if raw is None:
            return default
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            log.warning("Preference %s held invalid JSON; using default", key)
            return default

    def set_json(self, key: str, obj: Any) -> None:
        self.set(key, json.dumps(obj))
