"""Top-level navigation shell: bottom NavigationBar + swappable body.

Holds one instance of each view and switches the body content on navigation,
calling ``refresh()`` so a screen reloads its data each time it is shown.
"""

from __future__ import annotations

import logging
from typing import List

import flet as ft

from money_tracker.config import APP_NAME, APP_VERSION, AppPaths
from money_tracker.core.log_buffer import RingBufferHandler
from money_tracker.data.repositories.accounts import AccountRepository
from money_tracker.data.repositories.categories import CategoryRepository
from money_tracker.data.repositories.preferences import PreferencesRepository
from money_tracker.data.repositories.settings import SettingsRepository
from money_tracker.data.repositories.transactions import TransactionRepository
from money_tracker.models.settings import Settings
from money_tracker.utils.formatting import currency_symbol, parse_amount

from .views.accounts_view import AccountsView
from .views.add_expense_view import AddExpenseView
from .views.console_view import ConsoleView
from .views.dashboard_view import DashboardView
from .views.reports_view import ReportsView

log = logging.getLogger(__name__)


class AppShell:
    def __init__(
        self,
        page: ft.Page,
        ring: RingBufferHandler | None,
        accounts: AccountRepository,
        transactions: TransactionRepository,
        categories: CategoryRepository,
        settings: SettingsRepository,
        preferences: PreferencesRepository,
        paths: AppPaths,
    ) -> None:
        self._page = page
        self._settings = settings
        self._index = 0
        # App-bar title tracks the active screen (matches the nav labels below).
        self._titles = ["Home", "Add Expense", "Accounts", "Reports", "Console"]
        self._title_text = ft.Text(self._titles[0], size=40, weight=ft.FontWeight.BOLD)

        # One instance per screen (order matches the NavigationBar destinations).
        self._views = [
            DashboardView(
                page, accounts, transactions, categories, settings, preferences
            ),
            AddExpenseView(
                page, accounts, transactions, categories, settings, paths.images
            ),
            AccountsView(page, accounts, settings),
            ReportsView(
                page, accounts, transactions, categories, settings, paths.exports
            ),
            ConsoleView(page, ring),
        ]

        self._body = ft.Container(
            expand=True, padding=16, content=self._views[0].control
        )
        self._nav = ft.NavigationBar(
            selected_index=0,
            on_change=self._on_nav_change,
            destinations=[
                ft.NavigationBarDestination(icon=ft.Icons.DASHBOARD, label="Home"),
                ft.NavigationBarDestination(icon=ft.Icons.ADD_CIRCLE, label="Add"),
                ft.NavigationBarDestination(
                    icon=ft.Icons.ACCOUNT_BALANCE_WALLET, label="Accounts"
                ),
                ft.NavigationBarDestination(icon=ft.Icons.BAR_CHART, label="Reports"),
                ft.NavigationBarDestination(icon=ft.Icons.TERMINAL, label="Console"),
            ],
        )

    def mount(self) -> None:
        self._page.appbar = ft.AppBar(
            title=self._title_text,
            center_title=False,
            actions=[
                ft.IconButton(
                    icon=ft.Icons.INFO_OUTLINE,
                    tooltip="About",
                    on_click=lambda _: self._open_about_dialog(),
                ),
                ft.IconButton(
                    icon=ft.Icons.SETTINGS,
                    tooltip="Settings",
                    on_click=lambda _: self._open_settings_dialog(),
                ),
            ],
        )
        self._page.navigation_bar = self._nav
        self._page.add(ft.SafeArea(content=self._body, expand=True))
        self._refresh_current(0)

    def _on_nav_change(self, event: ft.ControlEvent) -> None:
        index = int(event.control.selected_index)
        self._index = index
        self._body.content = self._views[index].control
        self._body.update()
        self._title_text.value = self._titles[index]
        self._title_text.update()
        self._refresh_current(index)
        log.debug("Navigated to view #%d", index)

    def _refresh_current(self, index: int) -> None:
        refresh = getattr(self._views[index], "refresh", None)
        if callable(refresh):
            refresh()

    def _open_about_dialog(self) -> None:
        dialog = ft.AlertDialog(
            title=ft.Text(f"About {APP_NAME}"),
            content=ft.Container(
                width=300,
                content=ft.Column(
                    tight=True,
                    spacing=6,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Icon(ft.Icons.SAVINGS, size=40, color=ft.Colors.GREEN_600),
                        ft.Text(
                            APP_NAME,
                            size=18,
                            weight=ft.FontWeight.BOLD,
                            text_align=ft.TextAlign.CENTER,
                        ),
                        ft.Text(
                            "An app created by Jason Ereso",
                            text_align=ft.TextAlign.CENTER,
                        ),
                        ft.Text(
                            f"Version {APP_VERSION}",
                            size=12,
                            color=ft.Colors.GREY_600,
                        ),
                    ],
                ),
            ),
            actions=[
                ft.TextButton(content="Close", on_click=lambda _: self._page.pop_dialog()),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _open_settings_dialog(self) -> None:
        current = self._settings.get()

        enabled = ft.Switch(label="Limit daily spending", value=current.daily_limit_on)
        limit = ft.TextField(
            label="Daily limit",
            value=f"{current.daily_limit:.2f}" if current.daily_limit else "",
            hint_text="e.g. 300",
            keyboard_type=ft.KeyboardType.NUMBER,
            prefix=ft.Text(currency_symbol(current.currency)),
        )
        currency = ft.Dropdown(
            label="Currency",
            value=current.currency,
            options=[
                ft.dropdown.Option(key="PHP", text="PHP — ₱"),
                ft.dropdown.Option(key="USD", text="USD — $"),
                ft.dropdown.Option(key="EUR", text="EUR — €"),
            ],
        )

        def save(_: ft.ControlEvent) -> None:
            amount = 0.0
            if enabled.value:
                parsed = parse_amount(limit.value or "")
                if parsed is None:
                    limit.error_text = "Enter an amount greater than 0"
                    limit.update()
                    return
                amount = parsed
            updated = Settings(
                daily_limit=amount,
                daily_limit_on=bool(enabled.value),
                currency=currency.value or current.currency,
                log_level=current.log_level,
                theme_mode=current.theme_mode,
            )
            self._settings.update(updated)
            self._page.pop_dialog()
            self._refresh_current(self._index)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Settings"),
            content=ft.Container(
                width=320,
                content=ft.Column(
                    [enabled, limit, currency], tight=True, spacing=14
                ),
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton(content="Save", on_click=save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    @property
    def views(self) -> List[object]:
        return self._views
