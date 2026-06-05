from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class Transaction:
    id: Optional[int]
    item: str
    category_id: Optional[int]
    amount: float
    account_id: int
    image_path: Optional[str] = None
    note: Optional[str] = None
    created_at: Optional[datetime] = None
