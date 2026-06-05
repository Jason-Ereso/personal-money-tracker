"""Application configuration: writable paths, constants and defaults.

On packaged/mobile builds Flet exposes a writable, app-private directory via the
``FLET_APP_STORAGE_DATA`` environment variable. During desktop development we fall
back to a local ``storage/`` folder at the repository root.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Money Tracker"
APP_VERSION = "0.1.0"

DEFAULT_CURRENCY = "PHP"
DEFAULT_DAILY_LIMIT = 0.0  # 0 == disabled
LOG_RING_BUFFER_SIZE = 1000


@dataclass(frozen=True)
class AppPaths:
    """Resolved filesystem locations the app reads and writes."""

    storage: Path
    database: Path
    logs: Path
    images: Path
    exports: Path

    @classmethod
    def resolve(cls) -> "AppPaths":
        root = _storage_root()
        paths = cls(
            storage=root,
            database=root / "money_tracker.db",
            logs=root / "logs",
            images=root / "images",
            exports=root / "exports",
        )
        paths.ensure()
        return paths

    def ensure(self) -> None:
        self.storage.mkdir(parents=True, exist_ok=True)
        self.logs.mkdir(parents=True, exist_ok=True)
        self.images.mkdir(parents=True, exist_ok=True)
        self.exports.mkdir(parents=True, exist_ok=True)


def _storage_root() -> Path:
    env = os.getenv("FLET_APP_STORAGE_DATA")
    if env:
        # On Android, prefer a top-level, user-browsable folder so the DB,
        # exports and images are reachable from a file manager. This requires
        # "All files access" (requested at startup); if it isn't granted we
        # fall back to the app-private dir so the app always works.
        shared = _android_shared_dir()
        if shared is not None:
            return shared
        return Path(env)
    # Desktop / dev fallback: <repo root>/storage
    return Path(__file__).resolve().parents[1] / "storage"


def _android_shared_dir() -> "Path | None":
    # Only ever touch shared storage on a real Android device. ANDROID_DATA is
    # always set there and never on desktop, so this avoids Windows/macOS path
    # quirks (e.g. "/storage/..." resolving drive-relative).
    if not (os.getenv("ANDROID_DATA") or os.getenv("ANDROID_ROOT")):
        return None
    for base in ("/storage/emulated/0", "/sdcard"):
        base_path = Path(base)
        if not base_path.exists():
            continue
        candidate = base_path / APP_NAME.replace(" ", "")
        if _is_writable(candidate):
            return candidate
    return None


def _is_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False
