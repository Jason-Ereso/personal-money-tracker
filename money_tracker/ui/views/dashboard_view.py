"""Dashboard: customizable widgets, an animated 7-day expense chart, and a
compact, deletable recent-expense list.

Widget visibility is user-configurable and persisted in the ``preferences``
table, so the layout survives restarts.
"""

from __future__ import annotations

import logging
import math
from datetime import date
from typing import Dict, List, Tuple

import flet as ft
import flet.canvas as cv
from flet.controls.painting import Paint

from money_tracker.data.repositories.accounts import AccountRepository
from money_tracker.data.repositories.categories import CategoryRepository
from money_tracker.data.repositories.preferences import PreferencesRepository
from money_tracker.data.repositories.settings import SettingsRepository
from money_tracker.data.repositories.transactions import TransactionRepository
from money_tracker.models.transaction import Transaction
from money_tracker.utils.formatting import format_currency

log = logging.getLogger(__name__)

# (key, human label) — order is the order they appear on the dashboard.
_WIDGETS: List[Tuple[str, str]] = [
    ("total_balance", "Total balance"),
    ("spent_today", "Spent today"),
    ("balance_per_account", "Balance per account"),
    ("top_categories", "Top categories (this month)"),
    ("expenses_chart", "Expenses chart (7 days)"),
    ("recent_expenses", "Recent expenses"),
]
_PREF_KEY = "dashboard_widgets"
_MASK_KEY = "balance_masked"  # "1" / "0": hide balances behind the eye toggle
_MASK_TEXT = "••••••"
_CHART_DAYS = 7
_CHART_HEIGHT = 130  # px of plotting area for the tallest bar

# Donut chart geometry + a fixed slice palette (top 5 + "Other").
_PIE_SIZE = 150  # px square
_PIE_HOLE = 0.55  # inner radius as a fraction of the outer
_PIE_TOP_N = 5
_PIE_COLORS = [
    ft.Colors.GREEN_400,
    ft.Colors.BLUE_400,
    ft.Colors.ORANGE_400,
    ft.Colors.PURPLE_400,
    ft.Colors.TEAL_400,
    ft.Colors.GREY_400,  # "Other"
]


class DashboardView:
    def __init__(
        self,
        page: ft.Page,
        accounts: AccountRepository,
        transactions: TransactionRepository,
        categories: CategoryRepository,
        settings: SettingsRepository,
        preferences: PreferencesRepository,
    ) -> None:
        self._page = page
        self._accounts = accounts
        self._transactions = transactions
        self._categories = categories
        self._settings = settings
        self._prefs = preferences
        self._currency = "PHP"
        self._masked = False  # loaded from prefs in refresh()

        self._total = ft.Text("—", size=36, weight=ft.FontWeight.BOLD)
        self._subtitle = ft.Text(color=ft.Colors.GREY_600)
        self._today = ft.Text(weight=ft.FontWeight.BOLD, size=36)
        self._per_account = ft.Column(spacing=6)
        self._recent = ft.Column(spacing=0)
        self._chart_bars = self._build_chart_bars()
        self._pie_canvas = cv.Canvas(width=_PIE_SIZE, height=_PIE_SIZE)
        self._pie_legend = ft.Column(spacing=6, expand=True)

        # Each widget is one top-level control whose .visible we toggle.
        self._widgets: Dict[str, ft.Control] = {
            "total_balance": self._card(
                "Total balance", ft.Column([self._total, self._subtitle], spacing=4)
            ),
            "spent_today": self._card("Spent today", self._today),
            "balance_per_account": self._card(
                "Balance per account", self._per_account
            ),
            "top_categories": self._card(
                "Top categories · this month",
                ft.Row(
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=16,
                    controls=[self._pie_canvas, self._pie_legend],
                ),
            ),
            "expenses_chart": self._card(
                "Expenses · last 7 days", self._chart_view()
            ),
            "recent_expenses": ft.Column(
                spacing=4,
                controls=[
                    ft.Text("Recent expenses", size=18, weight=ft.FontWeight.BOLD),
                    self._recent,
                ],
            ),
        }

        # Top-right spending-limit pill (hidden until a daily limit is set).
        self._limit_label = ft.Text(size=12, weight=ft.FontWeight.W_600)
        self._limit_bar = ft.Container(height=4, border_radius=2, width=0)
        self._limit_bar_track = ft.Container(
            height=4,
            width=72,
            border_radius=2,
            bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.ON_SURFACE),
            content=ft.Row(controls=[self._limit_bar], spacing=0),
        )
        self._limit_pill = ft.Container(
            visible=False,
            padding=ft.Padding(left=10, top=6, right=10, bottom=6),
            border_radius=14,
            content=ft.Column(
                spacing=3,
                horizontal_alignment=ft.CrossAxisAlignment.END,
                controls=[self._limit_label, self._limit_bar_track],
            ),
        )
        self._eye_btn = ft.IconButton(
            icon=ft.Icons.VISIBILITY_OUTLINED,
            tooltip="Hide balances",
            on_click=lambda _: self._toggle_mask(),
        )

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text("Dashboard", size=24, weight=ft.FontWeight.BOLD),
                ft.Row(
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=2,
                    controls=[
                        self._limit_pill,
                        self._eye_btn,
                        ft.IconButton(
                            icon=ft.Icons.TUNE,
                            tooltip="Customize widgets",
                            on_click=lambda _: self._open_customize_dialog(),
                        ),
                    ],
                ),
            ],
        )
        self.control = ft.Column(
            spacing=16,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
            controls=[header, *(self._widgets[k] for k, _ in _WIDGETS)],
        )

    # --- construction helpers ------------------------------------------------
    def _card(self, title: str, body: ft.Control) -> ft.Card:
        return ft.Card(
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    spacing=8,
                    controls=[ft.Text(title, color=ft.Colors.GREY_600), body],
                ),
            )
        )

    def _build_chart_bars(self) -> List[Dict[str, ft.Control]]:
        bars = []
        for _ in range(_CHART_DAYS):
            bars.append(
                {
                    "amount": ft.Text("", size=9, color=ft.Colors.GREY_500),
                    "bar": ft.Container(
                        width=18,
                        height=2,
                        bgcolor=ft.Colors.GREEN_300,
                        border_radius=4,
                        animate=ft.Animation(600, ft.AnimationCurve.EASE_OUT),
                    ),
                    "day": ft.Text("", size=10, color=ft.Colors.GREY_500),
                }
            )
        return bars

    def _chart_view(self) -> ft.Control:
        columns = []
        for slot in self._chart_bars:
            columns.append(
                ft.Column(
                    expand=True,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=4,
                    controls=[
                        slot["amount"],
                        ft.Container(
                            height=_CHART_HEIGHT,
                            alignment=ft.Alignment.BOTTOM_CENTER,
                            content=slot["bar"],
                        ),
                        slot["day"],
                    ],
                )
            )
        return ft.Row(
            vertical_alignment=ft.CrossAxisAlignment.END,
            controls=columns,
        )

    # --- lifecycle -----------------------------------------------------------
    def refresh(self) -> None:
        settings = self._settings.get()
        self._currency = settings.currency
        self._masked = self._prefs.get(_MASK_KEY, "0") == "1"
        self._sync_eye_icon()

        total = self._accounts.total_balance()
        accounts = self._accounts.list()
        spent_today = self._transactions.total_spent_on()

        self._total.value = self._money(total)
        self._subtitle.value = f"Across {len(accounts)} active account(s)"
        self._today.value = format_currency(spent_today, self._currency)

        self._rebuild_per_account(accounts)
        self._rebuild_pie()
        self._rebuild_chart()
        self._rebuild_recent()
        self._update_limit_pill(spent_today, settings)
        self._apply_visibility()

        self._safe_update(self.control)
        log.debug("Dashboard refreshed (total=%.2f, today=%.2f)", total, spent_today)

    # --- balance masking (eye toggle) ----------------------------------------
    def _money(self, value: float) -> str:
        """Format a balance, or mask it behind the eye toggle."""
        if self._masked:
            return _MASK_TEXT
        return format_currency(value, self._currency)

    def _toggle_mask(self) -> None:
        self._masked = not self._masked
        self._prefs.set(_MASK_KEY, "1" if self._masked else "0")
        self.refresh()

    def _sync_eye_icon(self) -> None:
        self._eye_btn.icon = (
            ft.Icons.VISIBILITY_OFF_OUTLINED
            if self._masked
            else ft.Icons.VISIBILITY_OUTLINED
        )
        self._eye_btn.tooltip = "Show balances" if self._masked else "Hide balances"

    # --- spending-limit pill -------------------------------------------------
    def _update_limit_pill(self, spent_today: float, settings) -> None:
        limit = settings.daily_limit
        if not settings.daily_limit_on or limit <= 0:
            self._limit_pill.visible = False
            return
        self._limit_pill.visible = True
        ratio = spent_today / limit if limit else 0.0
        pct = int(round(ratio * 100))
        # Color bands: <50 green, 50-79 yellow, 80-99 orange, >=100 red.
        if ratio >= 1.0:
            color = ft.Colors.RED_400
        elif ratio >= 0.8:
            color = ft.Colors.ORANGE_400
        elif ratio >= 0.5:
            color = ft.Colors.AMBER_600
        else:
            color = ft.Colors.GREEN_500
        self._limit_pill.bgcolor = ft.Colors.with_opacity(0.14, color)
        self._limit_label.value = (
            f"{format_currency(spent_today, self._currency)}"
            f" / {format_currency(limit, self._currency)}  ·  {pct}%"
        )
        self._limit_label.color = color
        self._limit_bar.bgcolor = color
        self._limit_bar.width = max(0.0, min(1.0, ratio)) * 72

    def _apply_visibility(self) -> None:
        cfg = self._widget_config()
        for key, control in self._widgets.items():
            control.visible = cfg.get(key, True)

    def _widget_config(self) -> Dict[str, bool]:
        stored = self._prefs.get_json(_PREF_KEY, {})
        return {key: bool(stored.get(key, True)) for key, _ in _WIDGETS}

    # --- widget bodies -------------------------------------------------------
    def _rebuild_per_account(self, accounts) -> None:
        if not accounts:
            self._per_account.controls = [
                ft.Text("No accounts yet.", size=12, color=ft.Colors.GREY_500)
            ]
            return
        self._per_account.controls = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        a.name,
                        expand=True,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    ft.Text(
                        self._money(a.balance),
                        weight=ft.FontWeight.W_600,
                    ),
                ],
            )
            for a in accounts
        ]

    # --- top-categories donut ------------------------------------------------
    def _rebuild_pie(self) -> None:
        first_of_month = date.today().replace(day=1)
        totals = self._transactions.category_totals(start=first_of_month)
        slices = self._group_slices(totals)
        if not slices:
            self._pie_canvas.shapes = []
            self._pie_legend.controls = [
                ft.Text("No spending this month.", size=12, color=ft.Colors.GREY_500)
            ]
            return
        grand = sum(amount for _, amount in slices)
        self._pie_canvas.shapes = self._donut_shapes(slices, grand)
        self._pie_legend.controls = [
            self._legend_row(name, amount, amount / grand, color)
            for (name, amount), color in zip(slices, _PIE_COLORS)
        ]

    @staticmethod
    def _group_slices(totals: List[tuple]) -> List[tuple]:
        """Top N categories as-is, remainder folded into a single 'Other'."""
        if len(totals) <= _PIE_TOP_N:
            return list(totals)
        head = list(totals[:_PIE_TOP_N])
        other = sum(amount for _, amount in totals[_PIE_TOP_N:])
        if other > 0:
            head.append(("Other", other))
        return head

    def _donut_shapes(self, slices: List[tuple], grand: float) -> List[cv.Shape]:
        outer = _PIE_SIZE / 2
        inner = outer * _PIE_HOLE
        thickness = outer - inner
        mid_r = (outer + inner) / 2  # arc centerline
        box = _PIE_SIZE / 2 - mid_r  # inset so the stroked ring fits the canvas
        side = mid_r * 2
        shapes: List[cv.Shape] = []
        start = -math.pi / 2  # 12 o'clock
        for (_, amount), color in zip(slices, _PIE_COLORS):
            sweep = (amount / grand) * 2 * math.pi if grand else 0.0
            shapes.append(
                cv.Arc(
                    box,
                    box,
                    side,
                    side,
                    start,
                    sweep,
                    use_center=False,
                    paint=Paint(
                        color=color,
                        style=ft.PaintingStyle.STROKE,
                        stroke_width=thickness,
                    ),
                )
            )
            start += sweep
        return shapes

    def _legend_row(
        self, name: str, amount: float, fraction: float, color: str
    ) -> ft.Control:
        return ft.Row(
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(width=10, height=10, border_radius=2, bgcolor=color),
                ft.Text(
                    name,
                    size=12,
                    expand=True,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                ft.Text(f"{int(round(fraction * 100))}%", size=12, color=ft.Colors.GREY_600),
                ft.Text(
                    format_currency(amount, self._currency),
                    size=12,
                    weight=ft.FontWeight.W_600,
                ),
            ],
        )

    def _rebuild_chart(self) -> None:
        totals = self._transactions.daily_totals(_CHART_DAYS)
        max_value = max((t for _, t in totals), default=0.0)
        for slot, (day, value) in zip(self._chart_bars, totals):
            if max_value > 0:
                slot["bar"].height = max(2, value / max_value * (_CHART_HEIGHT - 6))
            else:
                slot["bar"].height = 2
            is_today = day == totals[-1][0]
            slot["bar"].bgcolor = (
                ft.Colors.GREEN_600 if is_today else ft.Colors.GREEN_300
            )
            slot["amount"].value = self._compact(value) if value > 0 else ""
            slot["day"].value = day.strftime("%a")

    @staticmethod
    def _compact(value: float) -> str:
        if value >= 1000:
            return f"{value / 1000:.1f}k"
        return f"{value:.0f}"

    def _rebuild_recent(self) -> None:
        account_names: Dict[int, str] = {
            a.id: a.name for a in self._accounts.list(include_archived=True)
        }
        category_names: Dict[int, str] = {
            c.id: c.name for c in self._categories.list()
        }
        expenses = self._transactions.recent(limit=15)
        if not expenses:
            self._recent.controls = [
                ft.Container(
                    padding=12,
                    content=ft.Text(
                        "No expenses yet. Add one from the Add tab.",
                        color=ft.Colors.GREY_500,
                    ),
                )
            ]
            return
        controls: List[ft.Control] = []
        for i, tx in enumerate(expenses):
            if i:
                controls.append(ft.Divider(height=1))
            controls.append(self._expense_row(tx, account_names, category_names))
        self._recent.controls = controls

    def _expense_row(
        self,
        tx: Transaction,
        account_names: Dict[int, str],
        category_names: Dict[int, str],
    ) -> ft.Control:
        parts = []
        if tx.created_at is not None:
            parts.append(tx.created_at.strftime("%b %d"))
        parts.append(account_names.get(tx.account_id, "—"))
        if tx.category_id and tx.category_id in category_names:
            parts.append(category_names[tx.category_id])
        if tx.note:
            parts.append(tx.note)
        subtitle = "  ·  ".join(parts)

        leading: List[ft.Control] = []
        if tx.image_path:
            leading.append(
                ft.Container(
                    content=ft.Image(
                        src=tx.image_path,
                        width=36,
                        height=36,
                        fit=ft.BoxFit.COVER,
                        border_radius=6,
                    ),
                    on_click=lambda _, p=tx.image_path: self._open_image_dialog(p),
                    tooltip="View image",
                )
            )

        return ft.Container(
            padding=ft.Padding(left=4, top=6, right=0, bottom=6),
            content=ft.Row(
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    *leading,
                    ft.Column(
                        expand=True,
                        spacing=1,
                        controls=[
                            ft.Text(
                                tx.item,
                                size=14,
                                weight=ft.FontWeight.W_600,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Text(
                                subtitle,
                                size=11,
                                color=ft.Colors.GREY_500,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                    ),
                    ft.Text(
                        format_currency(tx.amount, self._currency),
                        size=14,
                        weight=ft.FontWeight.W_600,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE,
                        icon_size=18,
                        icon_color=ft.Colors.RED_300,
                        tooltip="Delete",
                        on_click=lambda _, t=tx: self._open_delete_dialog(
                            t, account_names
                        ),
                    ),
                ],
            ),
        )

    # --- dialogs -------------------------------------------------------------
    def _open_customize_dialog(self) -> None:
        cfg = self._widget_config()
        switches = {
            key: ft.Switch(label=label, value=cfg.get(key, True))
            for key, label in _WIDGETS
        }

        def save(_: ft.ControlEvent) -> None:
            self._prefs.set_json(
                _PREF_KEY, {key: bool(sw.value) for key, sw in switches.items()}
            )
            self._page.pop_dialog()
            self._apply_visibility()
            self._safe_update(self.control)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Customize dashboard"),
            content=ft.Container(
                width=320,
                content=ft.Column(
                    [switches[key] for key, _ in _WIDGETS], tight=True, spacing=6
                ),
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton(content="Save", on_click=save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _open_image_dialog(self, path: str) -> None:
        dialog = ft.AlertDialog(
            content=ft.Image(src=path, width=320, fit=ft.BoxFit.CONTAIN),
            actions=[
                ft.TextButton(content="Close", on_click=lambda _: self._page.pop_dialog())
            ],
        )
        self._page.show_dialog(dialog)

    def _open_delete_dialog(
        self, tx: Transaction, account_names: Dict[int, str]
    ) -> None:
        account_name = account_names.get(tx.account_id, "the account")

        def confirm(_: ft.ControlEvent) -> None:
            self._transactions.delete(tx.id)
            self._page.pop_dialog()
            self.refresh()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Delete expense?"),
            content=ft.Text(
                f"“{tx.item}” ({format_currency(tx.amount, self._currency)}) will be "
                f"removed and the amount returned to {account_name}."
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton(content="Delete", on_click=confirm),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _safe_update(self, control: ft.Control) -> None:
        try:
            control.update()
        except Exception:
            pass  # not attached to the page yet
