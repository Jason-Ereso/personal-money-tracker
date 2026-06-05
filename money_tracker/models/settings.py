from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Settings:
    daily_limit: float = 0.0
    daily_limit_on: bool = False
    currency: str = "PHP"
    log_level: str = "INFO"
    theme_mode: str = "system"
