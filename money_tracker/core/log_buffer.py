"""In-memory ring-buffer logging handler that powers the Admin Console.

Keeps the most recent N log records and notifies UI subscribers as new records
arrive, so the console can render a live, terminal-style stream on the device.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Deque, List


@dataclass(frozen=True)
class LogEntry:
    timestamp: datetime
    level: str
    level_no: int
    logger: str
    message: str

    def formatted(self) -> str:
        return f"{self.timestamp:%H:%M:%S}  {self.level:<7} {self.logger}: {self.message}"


Subscriber = Callable[[LogEntry], None]


class RingBufferHandler(logging.Handler):
    """A logging handler that retains the last ``capacity`` records in memory."""

    def __init__(self, capacity: int = 1000) -> None:
        super().__init__()
        self._buffer: Deque[LogEntry] = deque(maxlen=capacity)
        self._subscribers: List[Subscriber] = []

    def emit(self, record: logging.LogRecord) -> None:
        entry = LogEntry(
            timestamp=datetime.fromtimestamp(record.created),
            level=record.levelname,
            level_no=record.levelno,
            logger=record.name,
            message=record.getMessage(),
        )
        self._buffer.append(entry)
        for callback in list(self._subscribers):
            try:
                callback(entry)
            except Exception:
                # A failing UI callback must never break logging.
                pass

    def snapshot(self) -> List[LogEntry]:
        return list(self._buffer)

    def subscribe(self, callback: Subscriber) -> Callable[[], None]:
        """Register a live listener; returns an unsubscribe function."""
        self._subscribers.append(callback)

        def unsubscribe() -> None:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

        return unsubscribe

    def clear(self) -> None:
        self._buffer.clear()
