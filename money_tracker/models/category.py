from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class Category:
    id: Optional[int]
    name: str
    icon: Optional[str] = None
