"""Data access for the single-row settings table."""

from __future__ import annotations

import logging
import sqlite3

from money_tracker.models.settings import Settings

log = logging.getLogger(__name__)


class SettingsRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self) -> Settings:
        row = self._conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        if row is None:
            return Settings()
        return Settings(
            daily_limit=float(row["daily_limit"]),
            daily_limit_on=bool(row["daily_limit_on"]),
            currency=row["currency"],
            log_level=row["log_level"],
            theme_mode=row["theme_mode"],
        )

    def update(self, settings: Settings) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE settings SET"
                " daily_limit = ?, daily_limit_on = ?, currency = ?,"
                " log_level = ?, theme_mode = ? WHERE id = 1",
                (
                    settings.daily_limit,
                    int(settings.daily_limit_on),
                    settings.currency,
                    settings.log_level,
                    settings.theme_mode,
                ),
            )
        log.info("Settings updated")
