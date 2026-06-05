"""Accounts screen: list balances and add / rename / adjust / archive accounts.

Every mutation goes through ``AccountRepository``, which writes an entry to the
``account_log`` audit table, so the history requirement is satisfied for free.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

import flet as ft

from money_tracker.data.repositories.accounts import AccountRepository
from money_tracker.data.repositories.settings import SettingsRepository
from money_tracker.models.account import Account, AccountType
from money_tracker.utils.formatting import currency_symbol, format_currency

log = logging.getLogger(__name__)

_TYPE_LABELS = {
    AccountType.CASH: "Cash",
    AccountType.EWALLET: "E-wallet",
    AccountType.BANK: "Bank",
}
_TYPE_ICONS = {
    AccountType.CASH: ft.Icons.PAYMENTS,
    AccountType.EWALLET: ft.Icons.ACCOUNT_BALANCE_WALLET,
    AccountType.BANK: ft.Icons.ACCOUNT_BALANCE,
}


def _parse_balance(text: str) -> Optional[float]:
    """Parse a balance (>= 0 allowed, including zero). None if invalid."""
    cleaned = (text or "").strip().replace(",", "")
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if value >= 0 else None


class AccountsView:
    def __init__(
        self,
        page: ft.Page,
        accounts: AccountRepository,
        settings: SettingsRepository,
    ) -> None:
        self._page = page
        self._accounts = accounts
        self._settings = settings
        self._currency = "PHP"

        self._list = ft.Column(spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)
        self._total = ft.Text("—", size=22, weight=ft.FontWeight.BOLD)

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Text("Accounts", size=24, weight=ft.FontWeight.BOLD),
                ft.Row(
                    spacing=4,
                    controls=[
                        ft.IconButton(
                            icon=ft.Icons.SWAP_HORIZ,
                            tooltip="Transfer between accounts",
                            on_click=lambda _: self._open_transfer_dialog(),
                        ),
                        ft.FilledButton(
                            content="Add",
                            icon=ft.Icons.ADD,
                            on_click=lambda _: self._open_add_dialog(),
                        ),
                    ],
                ),
            ],
        )
        total_card = ft.Card(
            content=ft.Container(
                padding=16,
                content=ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text("Total balance", color=ft.Colors.GREY_600),
                        self._total,
                    ],
                ),
            )
        )
        self.control = ft.Column(
            spacing=16,
            expand=True,
            controls=[header, total_card, self._list],
        )

    # --- lifecycle -----------------------------------------------------------
    def refresh(self) -> None:
        self._currency = self._settings.get().currency
        self._reload()

    def _reload(self) -> None:
        accounts = self._accounts.list()
        self._total.value = format_currency(
            self._accounts.total_balance(), self._currency
        )
        self._list.controls = (
            [self._account_card(a) for a in accounts]
            if accounts
            else [self._empty_state()]
        )
        self._safe_update(self._list)
        self._safe_update(self._total)

    def _empty_state(self) -> ft.Control:
        return ft.Container(
            padding=24,
            alignment=ft.Alignment.CENTER,
            content=ft.Text(
                "No accounts yet. Tap “Add” to create your first one.",
                color=ft.Colors.GREY_500,
            ),
        )

    def _account_card(self, account: Account) -> ft.Card:
        # Left side expands and the name ellipsises, so a long name can never
        # push the balance or the actions menu off-screen.
        identity = ft.Row(
            expand=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(
                    _TYPE_ICONS.get(account.type, ft.Icons.WALLET),
                    color=ft.Colors.GREEN_400,
                ),
                ft.Column(
                    expand=True,
                    spacing=2,
                    controls=[
                        ft.Text(
                            account.name,
                            size=16,
                            weight=ft.FontWeight.W_600,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        ft.Text(
                            _TYPE_LABELS.get(account.type, account.type.value),
                            size=12,
                            color=ft.Colors.GREY_500,
                        ),
                    ],
                ),
            ],
        )
        actions = ft.PopupMenuButton(
            icon=ft.Icons.MORE_VERT,
            tooltip="Actions",
            items=[
                ft.PopupMenuItem(
                    content="Rename",
                    icon=ft.Icons.EDIT_OUTLINED,
                    on_click=lambda _, a=account: self._open_rename_dialog(a),
                ),
                ft.PopupMenuItem(
                    content="Adjust balance",
                    icon=ft.Icons.TUNE,
                    on_click=lambda _, a=account: self._open_adjust_dialog(a),
                ),
                ft.PopupMenuItem(
                    content="History",
                    icon=ft.Icons.HISTORY,
                    on_click=lambda _, a=account: self._open_history_dialog(a),
                ),
                ft.PopupMenuItem(
                    content="Archive",
                    icon=ft.Icons.ARCHIVE_OUTLINED,
                    on_click=lambda _, a=account: self._open_archive_dialog(a),
                ),
            ],
        )
        return ft.Card(
            content=ft.Container(
                padding=ft.Padding(left=16, top=8, right=8, bottom=8),
                content=ft.Row(
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        identity,
                        ft.Text(
                            format_currency(account.balance, self._currency),
                            size=16,
                            weight=ft.FontWeight.W_600,
                        ),
                        actions,
                    ],
                ),
            )
        )

    # --- dialogs -------------------------------------------------------------
    def _open_add_dialog(self) -> None:
        name = ft.TextField(label="Account name", autofocus=True)
        type_dd = ft.Dropdown(
            label="Type",
            value=AccountType.CASH.value,
            options=[
                ft.dropdown.Option(key=t.value, text=_TYPE_LABELS[t])
                for t in AccountType
            ],
        )
        balance = ft.TextField(
            label="Opening balance",
            value="0",
            keyboard_type=ft.KeyboardType.NUMBER,
            prefix=ft.Text(currency_symbol(self._currency)),
        )

        def save(_: ft.ControlEvent) -> None:
            if not name.value or not name.value.strip():
                name.error_text = "Required"
                self._safe_update(name)
                return
            parsed = _parse_balance(balance.value)
            if parsed is None:
                balance.error_text = "Enter 0 or a positive number"
                self._safe_update(balance)
                return
            self._accounts.create(
                name.value.strip(), AccountType(type_dd.value), parsed
            )
            self._page.pop_dialog()
            self._reload()

        self._show_form_dialog("New account", [name, type_dd, balance], save)

    def _open_rename_dialog(self, account: Account) -> None:
        name = ft.TextField(label="Account name", value=account.name, autofocus=True)

        def save(_: ft.ControlEvent) -> None:
            if not name.value or not name.value.strip():
                name.error_text = "Required"
                self._safe_update(name)
                return
            self._accounts.rename(account.id, name.value.strip())
            self._page.pop_dialog()
            self._reload()

        self._show_form_dialog(f"Rename “{account.name}”", [name], save)

    def _open_adjust_dialog(self, account: Account) -> None:
        balance = ft.TextField(
            label="New balance",
            value=f"{account.balance:.2f}",
            keyboard_type=ft.KeyboardType.NUMBER,
            prefix=ft.Text(currency_symbol(self._currency)),
            autofocus=True,
        )
        hint = ft.Text(
            "Use this when you top up or reconcile the real account total.",
            size=12,
            color=ft.Colors.GREY_500,
        )

        def save(_: ft.ControlEvent) -> None:
            parsed = _parse_balance(balance.value)
            if parsed is None:
                balance.error_text = "Enter 0 or a positive number"
                self._safe_update(balance)
                return
            self._accounts.adjust_balance(account.id, parsed)
            self._page.pop_dialog()
            self._reload()

        self._show_form_dialog(f"Adjust “{account.name}”", [balance, hint], save)

    def _open_transfer_dialog(self) -> None:
        accounts = self._accounts.list()
        if len(accounts) < 2:
            self._show_info_dialog(
                "Transfer", "You need at least two accounts to transfer between."
            )
            return

        options = [ft.dropdown.Option(key=str(a.id), text=a.name) for a in accounts]
        from_dd = ft.Dropdown(
            label="From", value=str(accounts[0].id), options=list(options)
        )
        to_dd = ft.Dropdown(
            label="To", value=str(accounts[1].id), options=list(options)
        )
        amount = ft.TextField(
            label="Amount",
            keyboard_type=ft.KeyboardType.NUMBER,
            prefix=ft.Text(currency_symbol(self._currency)),
        )
        error = ft.Text(color=ft.Colors.RED_400, visible=False)

        def save(_: ft.ControlEvent) -> None:
            error.visible = False
            if from_dd.value == to_dd.value:
                error.value = "Pick two different accounts."
                error.visible = True
                self._safe_update(error)
                return
            parsed = _parse_balance(amount.value)
            if parsed is None or parsed <= 0:
                amount.error_text = "Enter an amount greater than 0"
                self._safe_update(amount)
                return
            self._accounts.transfer(int(from_dd.value), int(to_dd.value), parsed)
            self._page.pop_dialog()
            self._reload()

        self._show_form_dialog(
            "Transfer money", [from_dd, to_dd, amount, error], save, save_label="Transfer"
        )

    def _open_history_dialog(self, account: Account) -> None:
        entries = self._accounts.history(account_id=account.id)
        list_view = ft.ListView(spacing=2, expand=True)
        if entries:
            list_view.controls = [self._history_row(e) for e in entries]
        else:
            list_view.controls = [
                ft.Text("No activity yet.", color=ft.Colors.GREY_500)
            ]

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"History · {account.name}"),
            content=ft.Container(
                width=360,
                height=420,
                content=list_view,
            ),
            actions=[
                ft.FilledButton(content="Close", on_click=lambda _: self._page.pop_dialog())
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _history_row(self, entry: dict) -> ft.Control:
        icon, text = self._format_history(entry)
        return ft.Row(
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10,
            controls=[
                ft.Icon(icon, size=18, color=ft.Colors.GREEN_400),
                ft.Column(
                    expand=True,
                    spacing=0,
                    controls=[
                        ft.Text(text, size=13, max_lines=2),
                        ft.Text(
                            self._format_date(entry.get("created_at")),
                            size=11,
                            color=ft.Colors.GREY_500,
                        ),
                    ],
                ),
            ],
        )

    def _format_history(self, entry: dict):
        action = entry.get("action", "")
        old = entry.get("old_value")
        new = entry.get("new_value")
        if action == "created":
            return ft.Icons.ADD_CIRCLE_OUTLINE, "Account created"
        if action == "renamed":
            return ft.Icons.EDIT_OUTLINED, f"Renamed: {old} → {new}"
        if action == "balance_adjusted":
            return (
                ft.Icons.TUNE,
                f"Balance: {self._money(old)} → {self._money(new)}",
            )
        if action == "archived":
            return ft.Icons.ARCHIVE_OUTLINED, "Archived"
        if action == "transfer_out":
            return ft.Icons.NORTH_EAST, f"Sent {self._money(old)} {new or ''}".strip()
        if action == "transfer_in":
            return ft.Icons.SOUTH_WEST, f"Received {self._money(old)} {new or ''}".strip()
        return ft.Icons.CIRCLE, f"{action}: {old} → {new}"

    def _money(self, value: Optional[str]) -> str:
        try:
            return format_currency(float(value), self._currency)
        except (TypeError, ValueError):
            return str(value)

    @staticmethod
    def _format_date(raw: Optional[str]) -> str:
        if not raw:
            return ""
        try:
            return datetime.fromisoformat(raw).strftime("%b %d, %Y · %H:%M")
        except ValueError:
            return raw

    def _show_info_dialog(self, title: str, message: str) -> None:
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(title),
            content=ft.Text(message),
            actions=[
                ft.FilledButton(content="OK", on_click=lambda _: self._page.pop_dialog())
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _open_archive_dialog(self, account: Account) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self._accounts.archive(account.id)
            self._page.pop_dialog()
            self._reload()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Archive account?"),
            content=ft.Text(
                f"“{account.name}” will be hidden and excluded from your total "
                "balance. Its past expenses are kept."
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton(content="Archive", on_click=confirm),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    # --- helpers -------------------------------------------------------------
    def _show_form_dialog(self, title: str, fields, on_save, save_label: str = "Save") -> None:
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(title),
            content=ft.Container(
                width=320,
                content=ft.Column(fields, tight=True, spacing=12),
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton(content=save_label, on_click=on_save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _safe_update(self, control: ft.Control) -> None:
        try:
            control.update()
        except Exception:
            pass  # not attached to the page yet
