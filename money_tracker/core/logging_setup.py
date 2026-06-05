"""Central logging configuration.

Fans every log record out to three handlers:
  1. stdout            — visible in the real terminal during `flet run`
  2. ring buffer       — feeds the in-app Admin Console
  3. rotating file     — persists logs in app storage (survives restarts)
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from .log_buffer import RingBufferHandler

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_DATEFMT = "%H:%M:%S"

_ring_handler: Optional[RingBufferHandler] = None
_configured = False


def setup_logging(
    log_dir: Path,
    level: int = logging.INFO,
    buffer_size: int = 1000,
) -> RingBufferHandler:
    """Configure root logging once and return the ring-buffer handler."""
    global _ring_handler, _configured
    if _configured and _ring_handler is not None:
        return _ring_handler

    formatter = logging.Formatter(_FORMAT, datefmt=_DATEFMT)
    root = logging.getLogger()
    root.setLevel(level)

    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    root.addHandler(stream)

    file_handler = RotatingFileHandler(
        log_dir / "app.log",
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    ring = RingBufferHandler(capacity=buffer_size)
    ring.setFormatter(formatter)
    root.addHandler(ring)

    _ring_handler = ring
    _configured = True
    logging.getLogger(__name__).info(
        "Logging initialised (level=%s)", logging.getLevelName(level)
    )
    return ring


def get_ring_handler() -> Optional[RingBufferHandler]:
    return _ring_handler
