"""Data access for expense categories."""

from __future__ import annotations

import logging
import sqlite3
from typing import List, Optional

from money_tracker.models.category import Category

log = logging.getLogger(__name__)


class CategoryRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list(self) -> List[Category]:
        rows = self._conn.execute(
            "SELECT * FROM categories ORDER BY name COLLATE NOCASE"
        )
        return [self._to_category(row) for row in rows]

    def get(self, category_id: int) -> Optional[Category]:
        row = self._conn.execute(
            "SELECT * FROM categories WHERE id = ?", (category_id,)
        ).fetchone()
        return self._to_category(row) if row else None

    def find_by_name(self, name: str) -> Optional[Category]:
        row = self._conn.execute(
            "SELECT * FROM categories WHERE name = ? COLLATE NOCASE", (name.strip(),)
        ).fetchone()
        return self._to_category(row) if row else None

    def create(self, name: str, icon: Optional[str] = None) -> int:
        """Create a category. Raises sqlite3.IntegrityError on a duplicate name."""
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO categories (name, icon) VALUES (?, ?)",
                (name.strip(), icon),
            )
        category_id = int(cur.lastrowid)
        log.info("Created category #%s '%s'", category_id, name.strip())
        return category_id

    def rename(self, category_id: int, new_name: str) -> None:
        """Rename a category. Raises sqlite3.IntegrityError on a duplicate name."""
        with self._conn:
            self._conn.execute(
                "UPDATE categories SET name = ? WHERE id = ?",
                (new_name.strip(), category_id),
            )
        log.info("Renamed category #%s -> '%s'", category_id, new_name.strip())

    def delete(self, category_id: int) -> None:
        """Delete a category. Existing expenses keep their data; their
        ``category_id`` becomes NULL via ON DELETE SET NULL."""
        with self._conn:
            self._conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        log.info("Deleted category #%s", category_id)

    @staticmethod
    def _to_category(row: sqlite3.Row) -> Category:
        return Category(id=row["id"], name=row["name"], icon=row["icon"])
