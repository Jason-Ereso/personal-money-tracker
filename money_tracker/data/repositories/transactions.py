"""Data access for expense transactions and spend aggregates."""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, timedelta
from typing import List, Optional

from money_tracker.models.transaction import Transaction

log = logging.getLogger(__name__)


def _bucketize(
    start: date, end: date, by_day: dict, bucket: str
) -> List[tuple]:
    """Fold per-day totals into zero-filled day/week/month buckets, oldest
    first. Labels are short and chart-friendly."""
    out: List[tuple] = []
    if bucket == "week":
        cursor = start - timedelta(days=start.weekday())  # back to Monday
        while cursor <= end:
            total = sum(
                by_day.get((cursor + timedelta(days=i)).isoformat(), 0.0)
                for i in range(7)
            )
            out.append((cursor.strftime("%m/%d"), total))
            cursor += timedelta(days=7)
    elif bucket == "month":
        year, month = start.year, start.month
        while (year, month) <= (end.year, end.month):
            prefix = f"{year:04d}-{month:02d}"
            total = sum(v for k, v in by_day.items() if k[:7] == prefix)
            out.append((date(year, month, 1).strftime("%b"), total))
            month += 1
            if month > 12:
                month, year = 1, year + 1
    else:  # daily
        cursor = start
        while cursor <= end:
            out.append((str(cursor.day), by_day.get(cursor.isoformat(), 0.0)))
            cursor += timedelta(days=1)
    return out


class TransactionRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, tx: Transaction) -> int:
        """Insert an expense and deduct it from the source account atomically."""
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO transactions"
                " (item, category_id, amount, account_id, image_path, note,"
                "  created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, datetime('now', 'localtime'))",
                (
                    tx.item,
                    tx.category_id,
                    tx.amount,
                    tx.account_id,
                    tx.image_path,
                    tx.note,
                ),
            )
            tx_id = int(cur.lastrowid)
            self._conn.execute(
                "UPDATE accounts SET balance = balance - ? WHERE id = ?",
                (tx.amount, tx.account_id),
            )
        log.info(
            "Recorded expense #%s '%s' %.2f from account #%s",
            tx_id,
            tx.item,
            tx.amount,
            tx.account_id,
        )
        return tx_id

    def get(self, tx_id: int) -> Optional[Transaction]:
        row = self._conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
        return self._to_transaction(row) if row else None

    def recent(self, limit: int = 20) -> List[Transaction]:
        rows = self._conn.execute(
            "SELECT * FROM transactions ORDER BY created_at DESC, id DESC LIMIT ?",
            (limit,),
        )
        return [self._to_transaction(row) for row in rows]

    def delete(self, tx_id: int) -> Optional[Transaction]:
        """Delete an expense and refund its amount back to the source account.

        Returns the deleted transaction (so the caller can offer an undo), or
        ``None`` if it no longer exists.
        """
        tx = self.get(tx_id)
        if tx is None:
            return None
        with self._conn:
            self._conn.execute(
                "UPDATE accounts SET balance = balance + ? WHERE id = ?",
                (tx.amount, tx.account_id),
            )
            self._conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
            # Record the refund in the audit log so it shows up in reports.
            self._conn.execute(
                "INSERT INTO account_log"
                " (account_id, action, old_value, new_value, created_at)"
                " VALUES (?, 'refund', ?, ?, datetime('now', 'localtime'))",
                (tx.account_id, f"{tx.amount:.2f}", tx.item),
            )
        log.info(
            "Deleted expense #%s '%s' %.2f, refunded account #%s",
            tx_id,
            tx.item,
            tx.amount,
            tx.account_id,
        )
        return tx

    def query_report(
        self,
        start: Optional[date] = None,
        end: Optional[date] = None,
        account_id: Optional[int] = None,
        category_id: Optional[int] = None,
    ) -> List[dict]:
        """Return filtered expenses (newest first) as dicts with resolved
        account/category names, ready for export and the report preview."""
        sql = [
            "SELECT t.created_at AS created_at, t.item AS item, t.amount AS amount,",
            "       t.note AS note,",
            "       COALESCE(c.name, '') AS category,",
            "       COALESCE(a.name, '') AS account",
            "FROM transactions t",
            "LEFT JOIN categories c ON c.id = t.category_id",
            "LEFT JOIN accounts a ON a.id = t.account_id",
            "WHERE 1 = 1",
        ]
        params: list = []
        if start is not None:
            sql.append("AND date(t.created_at) >= ?")
            params.append(start.isoformat())
        if end is not None:
            sql.append("AND date(t.created_at) <= ?")
            params.append(end.isoformat())
        if account_id is not None:
            sql.append("AND t.account_id = ?")
            params.append(account_id)
        if category_id is not None:
            sql.append("AND t.category_id = ?")
            params.append(category_id)
        sql.append("ORDER BY t.created_at DESC, t.id DESC")
        rows = self._conn.execute(" ".join(sql), params).fetchall()
        return [
            {
                "date": (row["created_at"] or "")[:10],
                "_ts": row["created_at"] or "",
                "type": "Expense",
                "item": row["item"],
                "category": row["category"],
                "account": row["account"],
                "amount": float(row["amount"]),
                "note": row["note"] or "",
            }
            for row in rows
        ]

    def category_totals(
        self,
        start: Optional[date] = None,
        end: Optional[date] = None,
        account_id: Optional[int] = None,
        category_id: Optional[int] = None,
    ) -> List[tuple]:
        """Return ``[(category_name, total), ...]`` of expense spending grouped
        by category for the given filters, largest first. Used by the
        dashboard and reports top-categories charts. Null categories fold into
        'Uncategorized'."""
        sql = [
            "SELECT COALESCE(c.name, 'Uncategorized') AS name,",
            "       COALESCE(SUM(t.amount), 0) AS total",
            "FROM transactions t",
            "LEFT JOIN categories c ON c.id = t.category_id",
            "WHERE 1 = 1",
        ]
        params: list = []
        if start is not None:
            sql.append("AND date(t.created_at) >= ?")
            params.append(start.isoformat())
        if end is not None:
            sql.append("AND date(t.created_at) <= ?")
            params.append(end.isoformat())
        if account_id is not None:
            sql.append("AND t.account_id = ?")
            params.append(account_id)
        if category_id is not None:
            sql.append("AND t.category_id = ?")
            params.append(category_id)
        sql.append("GROUP BY name ORDER BY total DESC")
        rows = self._conn.execute(" ".join(sql), params).fetchall()
        return [(row["name"], float(row["total"])) for row in rows if row["total"] > 0]

    def spending_over_time(
        self,
        start: Optional[date] = None,
        end: Optional[date] = None,
        account_id: Optional[int] = None,
        category_id: Optional[int] = None,
        bucket: str = "day",
    ) -> List[tuple]:
        """Zero-filled spending series ``[(label, total), ...]`` across the
        range, grouped into day / week / month buckets. Honors the same
        account / category filters as the report. ``start=None`` means "from the
        first recorded expense"."""
        eff_end = end or date.today()
        if start is not None:
            eff_start = start
        else:
            row = self._conn.execute(
                "SELECT MIN(date(created_at)) AS m FROM transactions"
            ).fetchone()
            eff_start = date.fromisoformat(row["m"]) if row and row["m"] else eff_end
        if eff_start > eff_end:
            eff_start = eff_end

        sql = [
            "SELECT date(created_at) AS d, COALESCE(SUM(amount), 0) AS t",
            "FROM transactions",
            "WHERE date(created_at) BETWEEN ? AND ?",
        ]
        params: list = [eff_start.isoformat(), eff_end.isoformat()]
        if account_id is not None:
            sql.append("AND account_id = ?")
            params.append(account_id)
        if category_id is not None:
            sql.append("AND category_id = ?")
            params.append(category_id)
        sql.append("GROUP BY date(created_at)")
        by_day = {
            row["d"]: float(row["t"]) for row in self._conn.execute(" ".join(sql), params)
        }
        return _bucketize(eff_start, eff_end, by_day, bucket)

    def daily_totals(self, days: int = 7) -> List[tuple]:
        """Return ``[(date, total), ...]`` for the last ``days`` days, oldest
        first, zero-filled for days with no spending. Used by the chart."""
        today = date.today()
        start = today - timedelta(days=days - 1)
        rows = self._conn.execute(
            "SELECT date(created_at) AS d, COALESCE(SUM(amount), 0) AS t"
            " FROM transactions WHERE date(created_at) >= ?"
            " GROUP BY date(created_at)",
            (start.isoformat(),),
        )
        by_day = {row["d"]: float(row["t"]) for row in rows}
        result = []
        for offset in range(days):
            d = start + timedelta(days=offset)
            result.append((d, by_day.get(d.isoformat(), 0.0)))
        return result

    def total_spent_on(self, day: Optional[date] = None) -> float:
        """Total spent on a given day (defaults to today) across all accounts."""
        target = (day or date.today()).isoformat()
        cur = self._conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM transactions"
            " WHERE date(created_at) = ?",
            (target,),
        )
        return float(cur.fetchone()[0])

    @staticmethod
    def _to_transaction(row: sqlite3.Row) -> Transaction:
        created = row["created_at"]
        created_at = None
        if created:
            try:
                created_at = datetime.fromisoformat(created)
            except ValueError:
                created_at = None
        return Transaction(
            id=row["id"],
            item=row["item"],
            category_id=row["category_id"],
            amount=float(row["amount"]),
            account_id=row["account_id"],
            image_path=row["image_path"],
            note=row["note"],
            created_at=created_at,
        )
