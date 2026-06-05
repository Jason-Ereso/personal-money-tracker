from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class AccountType(str, Enum):
    CASH = "cash"
    EWALLET = "e-wallet"
    BANK = "bank"


@dataclass
class Account:
    id: Optional[int]
    name: str
    type: AccountType
    balance: float
    is_archived: bool = False
    created_at: Optional[datetime] = None
