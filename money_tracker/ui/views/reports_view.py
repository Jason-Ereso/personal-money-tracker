"""Reports & Export: filter expenses (date range / account / category), preview
the totals, and export to CSV, Excel, HTML, JSON or PDF.

Exports are written to the app's exports directory (``paths.exports``).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import flet as ft
import flet.canvas as cv

from money_tracker.ui import charts
from money_tracker.data.repositories.accounts import AccountRepository
from money_tracker.data.repositories.categories import CategoryRepository
from money_tracker.data.repositories.settings import SettingsRepository
from money_tracker.data.repositories.transactions import TransactionRepository
from money_tracker.services import export as export_service
from money_tracker.utils.formatting import format_currency

log = logging.getLogger(__name__)

_REPORT_PIE_SIZE = 140  # px square for the reports donut

_RANGES: List[Tuple[str, str]] = [
    ("all", "All time"),
    ("today", "Today"),
    ("7d", "Last 7 days"),
    ("30d", "Last 30 days"),
    ("month", "This month"),
    ("year", "This year"),
]
_EXPORTS: List[Tuple[str, str, str]] = [
    ("csv", "CSV", ft.Icons.GRID_ON),
    ("excel", "Excel", ft.Icons.TABLE_CHART),
    ("html", "HTML", ft.Icons.HTML),
    ("json", "JSON", ft.Icons.DATA_OBJECT),
    ("pdf", "PDF", ft.Icons.PICTURE_AS_PDF),
]


class ReportsView:
    def __init__(
        self,
        page: ft.Page,
        accounts: AccountRepository,
        transactions: TransactionRepository,
        categories: CategoryRepository,
        settings: SettingsRepository,
        exports_dir: Path,
    ) -> None:
        self._page = page
        self._accounts = accounts
        self._transactions = transactions
        self._categories = categories
        self._settings = settings
        self._exports_dir = Path(exports_dir)
        self._currency = "PHP"

        self._range = ft.Dropdown(
            label="Date range",
            value="month",
            options=[ft.dropdown.Option(key=k, text=t) for k, t in _RANGES],
            on_select=lambda _: self._recompute(),
        )
        self._account = ft.Dropdown(
            label="Account", value="all", on_select=lambda _: self._recompute()
        )
        self._category = ft.Dropdown(
            label="Category", value="all", on_select=lambda _: self._recompute()
        )

        self._summary = ft.Text(size=28, weight=ft.FontWeight.BOLD)
        self._summary_sub = ft.Text(color=ft.Colors.GREY_600)
        # Inline column (not a ListView) so it grows with the scrollable page.
        self._preview = ft.Column(spacing=0)
        self._expanded = False
        self._last_rows: List[Dict[str, Any]] = []
        self._expand_btn = ft.TextButton(
            content="Show all", visible=False, on_click=self._toggle_expand
        )
        self._feedback = ft.Text(visible=False, selectable=True)

        # Collapsible charts: a category donut + a spending-over-time bar chart,
        # both driven by the active filters.
        self._charts_open = False
        self._charts_toggle = ft.TextButton(
            content="▸  Charts", on_click=self._toggle_charts
        )
        self._chart_canvas = cv.Canvas(
            width=_REPORT_PIE_SIZE, height=_REPORT_PIE_SIZE
        )
        self._chart_legend = ft.Column(spacing=6, expand=True)
        self._donut_section = ft.Column(
            spacing=6,
            controls=[
                ft.Text(
                    "By category", size=13, weight=ft.FontWeight.W_600,
                    color=ft.Colors.GREY_600,
                ),
                ft.Row(
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=16,
                    controls=[self._chart_canvas, self._chart_legend],
                ),
            ],
        )
        self._bars_holder = ft.Container()
        self._time_section = ft.Column(
            spacing=6,
            controls=[
                ft.Text(
                    "Spending over time", size=13, weight=ft.FontWeight.W_600,
                    color=ft.Colors.GREY_600,
                ),
                self._bars_holder,
            ],
        )
        self._charts_body = ft.Column(
            spacing=16,
            visible=False,
            controls=[self._donut_section, self._time_section],
        )

        export_buttons = ft.Row(
            wrap=True,
            spacing=8,
            run_spacing=8,
            controls=[
                ft.FilledTonalButton(
                    content=label,
                    icon=icon,
                    on_click=lambda _, f=fmt: self._on_export(f),
                )
                for fmt, label, icon in _EXPORTS
            ],
        )

        self.control = ft.Column(
            spacing=14,
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            controls=[
                # Small top gap so the Date range field's floating label isn't
                # clipped against the app bar (the screen title was removed).
                ft.Container(height=4),
                self._range,
                ft.Row(
                    spacing=8,
                    controls=[
                        ft.Container(self._account, expand=True),
                        ft.Container(self._category, expand=True),
                    ],
                ),
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=2,
                            controls=[
                                ft.Text("Total in range", color=ft.Colors.GREY_600),
                                self._summary,
                                self._summary_sub,
                            ],
                        ),
                    )
                ),
                ft.Column(
                    spacing=8,
                    controls=[self._charts_toggle, self._charts_body],
                ),
                ft.Text("Export", size=16, weight=ft.FontWeight.BOLD),
                export_buttons,
                self._feedback,
                ft.Divider(),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text("Preview", size=16, weight=ft.FontWeight.BOLD),
                        self._expand_btn,
                    ],
                ),
                self._preview,
            ],
        )

    # --- lifecycle -----------------------------------------------------------
    def refresh(self) -> None:
        self._currency = self._settings.get().currency
        self._account.options = [
            ft.dropdown.Option(key="all", text="All accounts")
        ] + [
            ft.dropdown.Option(key=str(a.id), text=a.name)
            for a in self._accounts.list(include_archived=True)
        ]
        self._category.options = [
            ft.dropdown.Option(key="all", text="All categories")
        ] + [
            ft.dropdown.Option(key=str(c.id), text=c.name)
            for c in self._categories.list()
        ]
        self._feedback.visible = False
        self._recompute()

    # --- filtering -----------------------------------------------------------
    def _date_range(self) -> Tuple[Optional[date], Optional[date]]:
        today = date.today()
        preset = self._range.value or "all"
        if preset == "all":
            return None, None
        if preset == "today":
            return today, today
        if preset == "7d":
            return today - timedelta(days=6), today
        if preset == "30d":
            return today - timedelta(days=29), today
        if preset == "month":
            return today.replace(day=1), today
        if preset == "year":
            return today.replace(month=1, day=1), today
        return None, None

    def _selected_id(self, dropdown: ft.Dropdown) -> Optional[int]:
        value = dropdown.value
        return int(value) if value and value != "all" else None

    def _current_rows(self) -> List[Dict[str, Any]]:
        start, end = self._date_range()
        account_id = self._selected_id(self._account)
        category_id = self._selected_id(self._category)
        rows = self._transactions.query_report(
            start=start, end=end, account_id=account_id, category_id=category_id
        )
        # Transfers and refunds carry no category, so only fold them in when the
        # category filter is "All".
        if category_id is None:
            rows = rows + self._accounts.query_activity(
                start=start,
                end=end,
                account_id=account_id,
                actions=("transfer_out", "transfer_in", "refund"),
            )
        rows.sort(key=lambda r: r.get("_ts", ""), reverse=True)
        return rows

    def _current_summary(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        start, end = self._date_range()
        expenses = [r for r in rows if r.get("type") == "Expense"]
        return {
            "total": sum(r["amount"] for r in expenses),  # spending only
            "count": len(expenses),
            "start": start.isoformat() if start else "",
            "end": end.isoformat() if end else "",
            "account": self._label(self._account),
            "category": self._label(self._category),
        }

    @staticmethod
    def _label(dropdown: ft.Dropdown) -> str:
        for opt in dropdown.options or []:
            if opt.key == dropdown.value and not str(opt.key) == "all":
                return opt.text or ""
        return ""

    def _recompute(self) -> None:
        rows = self._current_rows()
        self._last_rows = rows
        expenses = [r for r in rows if r.get("type") == "Expense"]
        total = sum(r["amount"] for r in expenses)
        self._summary.value = format_currency(total, self._currency)
        others = len(rows) - len(expenses)
        sub = f"{len(expenses)} expense(s)"
        if others:
            sub += f"  ·  {others} transfer/refund"
        self._summary_sub.value = sub
        self._rebuild_preview(rows)
        self._rebuild_charts()
        self._safe_update(self.control)

    # --- charts --------------------------------------------------------------
    def _toggle_charts(self, _: ft.ControlEvent) -> None:
        self._charts_open = not self._charts_open
        self._charts_body.visible = self._charts_open
        self._charts_toggle.content = "▾  Charts" if self._charts_open else "▸  Charts"
        self._safe_update(self.control)

    def _bucket_for(self, start: Optional[date], end: Optional[date]) -> str:
        if start is None:  # "All time" — usually long, so coarse buckets
            return "month"
        span = ((end or date.today()) - start).days
        if span <= 31:
            return "day"
        if span <= 182:
            return "week"
        return "month"

    def _rebuild_charts(self) -> None:
        start, end = self._date_range()
        account_id = self._selected_id(self._account)
        category_id = self._selected_id(self._category)
        money = lambda v: format_currency(v, self._currency)  # noqa: E731

        # Donut breaks down spending by category; pointless when one category is
        # filtered, so hide it then.
        if category_id is None:
            self._donut_section.visible = True
            totals = self._transactions.category_totals(
                start=start, end=end, account_id=account_id
            )
            charts.render_donut(
                self._chart_canvas,
                self._chart_legend,
                totals,
                money,
                size=_REPORT_PIE_SIZE,
            )
        else:
            self._donut_section.visible = False

        series = self._transactions.spending_over_time(
            start=start,
            end=end,
            account_id=account_id,
            category_id=category_id,
            bucket=self._bucket_for(start, end),
        )
        self._bars_holder.content = charts.bar_chart(series, money, height=120)

    _COLLAPSED_LIMIT = 5

    def _toggle_expand(self, _: ft.ControlEvent) -> None:
        self._expanded = not self._expanded
        self._rebuild_preview(self._last_rows)
        self._safe_update(self._preview)
        self._safe_update(self._expand_btn)

    def _rebuild_preview(self, rows: List[Dict[str, Any]]) -> None:
        if not rows:
            self._preview.controls = [
                ft.Container(
                    padding=12,
                    content=ft.Text(
                        "No activity matches these filters.",
                        color=ft.Colors.GREY_500,
                    ),
                )
            ]
            self._expand_btn.visible = False
            return
        shown = rows if self._expanded else rows[: self._COLLAPSED_LIMIT]
        controls: List[ft.Control] = []
        for i, row in enumerate(shown):
            if i:
                controls.append(ft.Divider(height=1))
            controls.append(self._preview_row(row))
        self._preview.controls = controls
        if len(rows) > self._COLLAPSED_LIMIT:
            self._expand_btn.visible = True
            self._expand_btn.content = (
                "Collapse" if self._expanded else f"Show all ({len(rows)})"
            )
        else:
            self._expand_btn.visible = False

    def _preview_row(self, row: Dict[str, Any]) -> ft.Control:
        parts = [row["date"]]
        if row.get("type") and row["type"] != "Expense":
            parts.append(row["type"])
        if row.get("account"):
            parts.append(row["account"])
        if row.get("category"):
            parts.append(row["category"])
        sub = "  ·  ".join(parts)
        return ft.Container(
            padding=ft.Padding(left=4, top=6, right=4, bottom=6),
            content=ft.Row(
                controls=[
                    ft.Column(
                        expand=True,
                        spacing=1,
                        controls=[
                            ft.Text(
                                row["item"],
                                size=14,
                                weight=ft.FontWeight.W_600,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Text(sub, size=11, color=ft.Colors.GREY_500),
                        ],
                    ),
                    ft.Text(
                        format_currency(row["amount"], self._currency),
                        size=14,
                        weight=ft.FontWeight.W_600,
                    ),
                ],
            ),
        )

    # --- export --------------------------------------------------------------
    def _on_export(self, fmt: str) -> None:
        rows = self._current_rows()
        summary = self._current_summary(rows)
        ext = export_service.FORMATS[fmt]
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = self._exports_dir / f"expenses_{self._range.value}_{stamp}.{ext}"
        try:
            export_service.export(
                fmt, rows, dest, currency=self._currency, summary=summary
            )
        except Exception as exc:  # keep the UI alive on any export error
            log.exception("Export failed")
            self._feedback.value = f"Export failed: {exc}"
            self._feedback.color = ft.Colors.RED_400
            self._feedback.visible = True
            self._safe_update(self._feedback)
            return
        self._feedback.value = f"Saved {len(rows)} row(s) to {dest}"
        self._feedback.color = ft.Colors.GREEN_700
        self._feedback.visible = True
        self._safe_update(self._feedback)

    def _safe_update(self, control: ft.Control) -> None:
        try:
            control.update()
        except Exception:
            pass  # not attached to the page yet
