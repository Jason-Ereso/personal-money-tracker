"""Data access for accounts, including the account audit log."""

from __future__ import annotations

import logging
import sqlite3
from datetime import date
from typing import List, Optional

from money_tracker.models.account import Account, AccountType

log = logging.getLogger(__name__)


class AccountRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    # --- reads ---------------------------------------------------------------
    def list(self, include_archived: bool = False) -> List[Account]:
        query = "SELECT * FROM accounts"
        if not include_archived:
            query += " WHERE is_archived = 0"
        query += " ORDER BY name COLLATE NOCASE"
        return [self._to_account(row) for row in self._conn.execute(query)]

    def get(self, account_id: int) -> Optional[Account]:
        row = self._conn.execute(
            "SELECT * FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()
        return self._to_account(row) if row else None

    def total_balance(self) -> float:
        cur = self._conn.execute(
            "SELECT COALESCE(SUM(balance), 0) FROM accounts WHERE is_archived = 0"
        )
        return float(cur.fetchone()[0])

    def history(self, account_id: Optional[int] = None, limit: int = 200) -> List[dict]:
        """Return audit-log entries (newest first) — created, renamed,
        balance_adjusted, archived, transfer_in, transfer_out — optionally
        scoped to one account."""
        sql = [
            "SELECT al.action AS action, al.old_value AS old_value,",
            "       al.new_value AS new_value, al.created_at AS created_at,",
            "       COALESCE(a.name, '') AS account_name",
            "FROM account_log al",
            "LEFT JOIN accounts a ON a.id = al.account_id",
        ]
        params: list = []
        if account_id is not None:
            sql.append("WHERE al.account_id = ?")
            params.append(account_id)
        sql.append("ORDER BY al.created_at DESC, al.id DESC LIMIT ?")
        params.append(limit)
        rows = self._conn.execute(" ".join(sql), params).fetchall()
        return [
            {
                "action": row["action"],
                "old_value": row["old_value"],
                "new_value": row["new_value"],
                "created_at": row["created_at"],
                "account_name": row["account_name"],
            }
            for row in rows
        ]

    def query_activity(
        self,
        start: Optional[date] = None,
        end: Optional[date] = None,
        account_id: Optional[int] = None,
        actions: Optional[tuple] = None,
    ) -> List[dict]:
        """Return account_log events (transfers, refunds, ...) as report rows,
        newest first, filtered by date / account / action set."""
        sql = [
            "SELECT al.action AS action, al.old_value AS old_value,",
            "       al.new_value AS new_value, al.created_at AS created_at,",
            "       COALESCE(a.name, '') AS account",
            "FROM account_log al",
            "LEFT JOIN accounts a ON a.id = al.account_id",
            "WHERE 1 = 1",
        ]
        params: list = []
        if actions:
            placeholders = ",".join("?" for _ in actions)
            sql.append(f"AND al.action IN ({placeholders})")
            params.extend(actions)
        if start is not None:
            sql.append("AND date(al.created_at) >= ?")
            params.append(start.isoformat())
        if end is not None:
            sql.append("AND date(al.created_at) <= ?")
            params.append(end.isoformat())
        if account_id is not None:
            sql.append("AND al.account_id = ?")
            params.append(account_id)
        sql.append("ORDER BY al.created_at DESC, al.id DESC")
        rows = self._conn.execute(" ".join(sql), params).fetchall()
        return [self._activity_to_row(row) for row in rows]

    @staticmethod
    def _activity_to_row(row: sqlite3.Row) -> dict:
        action = row["action"]
        new_value = row["new_value"] or ""
        try:
            amount = float(row["old_value"])
        except (TypeError, ValueError):
            amount = 0.0
        if action == "transfer_out":
            type_label, item = "Transfer out", f"Transfer {new_value}"  # "to Bank"
        elif action == "transfer_in":
            type_label, item = "Transfer in", f"Transfer {new_value}"  # "from Cash"
        elif action == "refund":
            type_label, item = "Refund", f"Refund: {new_value}"
        else:
            type_label, item = action, new_value
        created = row["created_at"] or ""
        return {
            "date": created[:10],
            "_ts": created,
            "type": type_label,
            "item": item,
            "category": "",
            "account": row["account"],
            "amount": amount,
            "note": "",
        }

    # --- writes (all audit-logged) ------------------------------------------
    def create(self, name: str, type: AccountType, balance: float = 0.0) -> int:
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO accounts (name, type, balance, created_at)"
                " VALUES (?, ?, ?, datetime('now', 'localtime'))",
                (name, type.value, balance),
            )
            account_id = int(cur.lastrowid)
            self._audit(account_id, "created", None, name)
        log.info("Created account #%s '%s' (%s)", account_id, name, type.value)
        return account_id

    def rename(self, account_id: int, new_name: str) -> None:
        old = self.get(account_id)
        with self._conn:
            self._conn.execute(
                "UPDATE accounts SET name = ? WHERE id = ?", (new_name, account_id)
            )
            self._audit(account_id, "renamed", old.name if old else None, new_name)
        log.info("Renamed account #%s -> '%s'", account_id, new_name)

    def adjust_balance(self, account_id: int, new_balance: float) -> None:
        old = self.get(account_id)
        with self._conn:
            self._conn.execute(
                "UPDATE accounts SET balance = ? WHERE id = ?",
                (new_balance, account_id),
            )
            self._audit(
                account_id,
                "balance_adjusted",
                f"{old.balance:.2f}" if old else None,
                f"{new_balance:.2f}",
            )
        log.info("Adjusted balance of account #%s -> %.2f", account_id, new_balance)

    def transfer(self, from_id: int, to_id: int, amount: float) -> None:
        """Move ``amount`` from one account to another atomically, logging both
        sides in the audit table. Used for ATM withdrawals, e-wallet→bank, etc."""
        src = self.get(from_id)
        dst = self.get(to_id)
        with self._conn:
            self._conn.execute(
                "UPDATE accounts SET balance = balance - ? WHERE id = ?",
                (amount, from_id),
            )
            self._conn.execute(
                "UPDATE accounts SET balance = balance + ? WHERE id = ?",
                (amount, to_id),
            )
            to_name = dst.name if dst else str(to_id)
            from_name = src.name if src else str(from_id)
            self._audit(from_id, "transfer_out", f"{amount:.2f}", f"to {to_name}")
            self._audit(to_id, "transfer_in", f"{amount:.2f}", f"from {from_name}")
        log.info(
            "Transferred %.2f from account #%s to #%s", amount, from_id, to_id
        )

    def archive(self, account_id: int) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE accounts SET is_archived = 1 WHERE id = ?", (account_id,)
            )
            self._audit(account_id, "archived", None, None)
        log.info("Archived account #%s", account_id)

    # --- helpers -------------------------------------------------------------
    def _audit(
        self,
        account_id: int,
        action: str,
        old_value: Optional[str],
        new_value: Optional[str],
    ) -> None:
        self._conn.execute(
            "INSERT INTO account_log"
            " (account_id, action, old_value, new_value, created_at)"
            " VALUES (?, ?, ?, ?, datetime('now', 'localtime'))",
            (account_id, action, old_value, new_value),
        )

    @staticmethod
    def _to_account(row: sqlite3.Row) -> Account:
        return Account(
            id=row["id"],
            name=row["name"],
            type=AccountType(row["type"]),
            balance=float(row["balance"]),
            is_archived=bool(row["is_archived"]),
        )
