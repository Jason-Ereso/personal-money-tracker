"""Add Expense screen: record a spend, deduct it, and warn on the daily limit.

Supports an optional image attachment (receipt photo); the picked file is copied
into the app's images directory and the path stored on the transaction.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Optional

import flet as ft

from money_tracker.data.repositories.accounts import AccountRepository
from money_tracker.data.repositories.categories import CategoryRepository
from money_tracker.data.repositories.settings import SettingsRepository
from money_tracker.data.repositories.transactions import TransactionRepository
from money_tracker.models.transaction import Transaction
from money_tracker.utils.formatting import (
    currency_symbol,
    format_currency,
    parse_amount,
)

log = logging.getLogger(__name__)


class AddExpenseView:
    def __init__(
        self,
        page: ft.Page,
        accounts: AccountRepository,
        transactions: TransactionRepository,
        categories: CategoryRepository,
        settings: SettingsRepository,
        images_dir: Path,
    ) -> None:
        self._page = page
        self._accounts = accounts
        self._transactions = transactions
        self._categories = categories
        self._settings = settings
        self._images_dir = Path(images_dir)
        self._currency = "PHP"
        self._image_path: Optional[str] = None

        # File picker is a page service; register it once.
        self._picker = ft.FilePicker()
        page.services.append(self._picker)

        self._item = ft.TextField(label="Item / product", autofocus=False)
        self._amount = ft.TextField(
            label="Amount",
            keyboard_type=ft.KeyboardType.NUMBER,
            prefix=ft.Text(currency_symbol(self._currency)),
        )
        # menu_height caps the open dropdown to ~6 rows (each ~48px) and scrolls.
        # expand=True makes the dropdown fill the row (Dropdowns ignore the column's
        # STRETCH, unlike TextFields); the ⋮ menu sits at the end of the same row.
        self._category = ft.Dropdown(
            label="Category", options=[], expand=True, menu_height=288
        )
        self._category_row = ft.Row(
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self._category,
                ft.PopupMenuButton(
                    icon=ft.Icons.MORE_VERT,
                    tooltip="Categories",
                    items=[
                        ft.PopupMenuItem(
                            content="New category",
                            icon=ft.Icons.ADD,
                            on_click=lambda _: self._open_add_category_dialog(),
                        ),
                        ft.PopupMenuItem(
                            content="Manage categories",
                            icon=ft.Icons.EDIT_NOTE,
                            on_click=lambda _: self._open_manage_categories_dialog(),
                        ),
                    ],
                ),
            ],
        )
        # expand + Row wrapper so the dropdown fills the screen width like the fields.
        self._account = ft.Dropdown(label="Pay from", options=[], expand=True)
        self._account_row = ft.Row(controls=[self._account])
        self._note = ft.TextField(label="Note (optional)", multiline=True, min_lines=1)

        # Image attachment: a thumbnail (hidden until set) + attach/clear buttons.
        self._thumb = ft.Image(
            src="", width=150, height=150, fit=ft.BoxFit.COVER,
            border_radius=8, visible=False,
        )

        self._clear_image_btn = ft.IconButton(
            icon=ft.Icons.CLOSE,
            icon_color=ft.Colors.WHITE,
            icon_size=18,
            bgcolor=ft.Colors.with_opacity(0.45, ft.Colors.BLACK),  # circular, matches hover
            tooltip="Remove image",
            visible=False,
            on_click=lambda _: self._clear_image(),
        )

        # Buttons on top; the attached-image thumbnail sits on its own row below.
        self._thumb_row = ft.Row(
        alignment=ft.MainAxisAlignment.CENTER,
        visible=False,
        controls=[
            ft.Stack(
                width=150,            # match the image size below
                height=150,
                controls=[
                    self._thumb,
                    ft.Container(
                        top=0,
                        right=0,
                        content=self._clear_image_btn,
                    ),
                ],
            )
        ],
    )

        self._image_row = ft.Column(
            spacing=10,
            controls=[
                ft.Row(
                    spacing=8,
                    controls=[
                        ft.OutlinedButton(
                            content="Camera",
                            icon=ft.Icons.PHOTO_CAMERA_OUTLINED,
                            expand=True,
                            on_click=self._on_capture_image,
                        ),
                        ft.OutlinedButton(
                            content="Gallery",
                            icon=ft.Icons.IMAGE_OUTLINED,
                            expand=True,
                            on_click=self._on_attach_image,
                        ),
                    ],
                ),
                self._thumb_row,
            ],
        )
        self._perm_handler = None  # lazily created on first camera use
        self._feedback = ft.Text(visible=False)
        self._no_accounts = ft.Text(
            "Add an account first (Accounts tab) before recording an expense.",
            color=ft.Colors.AMBER_700,
            visible=False,
        )
        self._save_btn = ft.FilledButton(
            content="Save expense",
            icon=ft.Icons.CHECK,
            on_click=self._on_save,
        )

        self.control = ft.Column(
            spacing=16,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
            # Stretch every child to the same full width: uniform input boxes and a
            # full-width Save button beneath the Camera/Gallery row.
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                self._no_accounts,
                self._item,
                self._amount,
                self._category_row,
                self._account_row,
                self._note,
                self._image_row,
                self._save_btn,
                self._feedback,
            ],
        )

    # --- lifecycle -----------------------------------------------------------
    def refresh(self) -> None:
        self._currency = self._settings.get().currency
        self._amount.prefix = ft.Text(currency_symbol(self._currency))

        categories = self._categories.list()
        self._category.options = [
            ft.dropdown.Option(key=str(c.id), text=c.name) for c in categories
        ]

        accounts = self._accounts.list()
        self._account.options = [
            ft.dropdown.Option(key=str(a.id), text=a.name) for a in accounts
        ]
        has_accounts = bool(accounts)
        self._no_accounts.visible = not has_accounts
        self._save_btn.disabled = not has_accounts
        if has_accounts and self._account.value is None:
            self._account.value = str(accounts[0].id)

        self._safe_update(self.control)

    # --- events --------------------------------------------------------------
    def _on_save(self, _: ft.ControlEvent) -> None:
        self._clear_errors()

        # Collect every problem so the pop-up can list them all at once (the
        # fields are also flagged inline).
        problems: list[str] = []

        item = (self._item.value or "").strip()
        if not item:
            self._item.error_text = "Required"
            problems.append("Item / product is required.")

        amount = parse_amount(self._amount.value or "")
        if amount is None:
            self._amount.error_text = "Enter an amount greater than 0"
            problems.append("Enter an amount greater than 0.")

        if not self._account.value:
            self._account.error_text = "Pick an account"
            problems.append("Pick an account to pay from.")

        if problems:
            self._safe_update(self.control)
            self._open_required_dialog(problems)
            return

        account = self._accounts.get(int(self._account.value))
        settings = self._settings.get()

        warnings: list[tuple[str, str]] = []
        if account is not None and (account.balance - amount) < 0:
            warnings.append(
                (
                    "Negative balance",
                    f"{account.name} will go to "
                    f"{format_currency(account.balance - amount, self._currency)}.",
                )
            )
        if settings.daily_limit_on and settings.daily_limit > 0:
            today = self._transactions.total_spent_on()
            if today + amount > settings.daily_limit:
                warnings.append(
                    (
                        "Over daily limit",
                        f"Today would reach "
                        f"{format_currency(today + amount, self._currency)} of "
                        f"{format_currency(settings.daily_limit, self._currency)}.",
                    )
                )

        if warnings:
            self._open_warning_dialog(warnings, item, amount)
            return

        self._commit(item, amount)

    def _open_required_dialog(self, problems: list[str]) -> None:
        rows = [
            ft.Row(
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color=ft.Colors.RED_400, size=18),
                    ft.Text(p, expand=True),
                ],
            )
            for p in problems
        ]
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Missing information"),
            content=ft.Container(
                width=320, content=ft.Column(rows, tight=True, spacing=12)
            ),
            actions=[
                ft.FilledButton(content="OK", on_click=lambda _: self._page.pop_dialog()),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _open_warning_dialog(self, warnings, item: str, amount: float) -> None:
        rows = [
            ft.Row(
                vertical_alignment=ft.CrossAxisAlignment.START,
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.WARNING_AMBER, color=ft.Colors.AMBER, size=20),
                    ft.Column(
                        expand=True,
                        spacing=0,
                        controls=[
                            ft.Text(title, weight=ft.FontWeight.W_600),
                            ft.Text(detail, size=12, color=ft.Colors.GREY_500),
                        ],
                    ),
                ],
            )
            for title, detail in warnings
        ]

        def proceed(_: ft.ControlEvent) -> None:
            self._page.pop_dialog()
            self._commit(item, amount)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Heads up"),
            content=ft.Container(
                width=320, content=ft.Column(rows, tight=True, spacing=14)
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton(content="Add anyway", on_click=proceed),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _open_add_category_dialog(self) -> None:
        name = ft.TextField(label="Category name", autofocus=True)

        def save(_: ft.ControlEvent) -> None:
            text = (name.value or "").strip()
            if not text:
                name.error_text = "Required"
                self._safe_update(name)
                return
            existing = self._categories.find_by_name(text)
            if existing:
                new_id = existing.id
            else:
                try:
                    new_id = self._categories.create(text)
                except sqlite3.IntegrityError:
                    name.error_text = "Already exists"
                    self._safe_update(name)
                    return
            self._page.pop_dialog()
            self._reload_categories(select_id=new_id)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("New category"),
            content=ft.Container(width=320, content=name),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton(content="Add", on_click=save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _open_manage_categories_dialog(self) -> None:
        categories = self._categories.list()
        rows: list[tuple[int, ft.TextField]] = []
        # ListView (not Column) scrolls reliably inside a bounded-height dialog.
        list_col = ft.ListView(spacing=8, expand=True)

        def build_row(cat) -> ft.Row:
            field = ft.TextField(value=cat.name, expand=True, dense=True)
            rows.append((cat.id, field))

            def delete(_: ft.ControlEvent, c=cat, f=field) -> None:
                self._categories.delete(c.id)
                rows[:] = [(cid, fld) for cid, fld in rows if cid != c.id]
                list_col.controls[:] = [
                    r for r in list_col.controls if getattr(r, "data", None) != c.id
                ]
                self._safe_update(list_col)

            row = ft.Row(
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    field,
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE,
                        icon_color=ft.Colors.RED_300,
                        tooltip="Delete",
                        on_click=delete,
                    ),
                ],
            )
            row.data = cat.id
            return row

        if categories:
            list_col.controls = [build_row(c) for c in categories]
        else:
            list_col.controls = [
                ft.Text("No categories yet.", color=ft.Colors.GREY_500)
            ]

        def save_names(_: ft.ControlEvent) -> None:
            for cid, field in rows:
                new_name = (field.value or "").strip()
                if not new_name:
                    continue
                try:
                    self._categories.rename(cid, new_name)
                except sqlite3.IntegrityError:
                    field.error_text = "Duplicate"
                    self._safe_update(field)
                    return
            self._page.pop_dialog()
            self._reload_categories()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Manage categories"),
            content=ft.Container(
                width=340,
                height=400,
                content=ft.Column(
                    expand=True,
                    spacing=8,
                    controls=[
                        ft.Text(
                            "Rename inline, then Save. Deleting keeps past expenses "
                            "(they become uncategorised).",
                            size=12,
                            color=ft.Colors.GREY_500,
                        ),
                        list_col,
                    ],
                ),
            ),
            actions=[
                ft.TextButton(content="Close", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton(content="Save", on_click=save_names),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _reload_categories(self, select_id: int | None = None) -> None:
        categories = self._categories.list()
        self._category.options = [
            ft.dropdown.Option(key=str(c.id), text=c.name) for c in categories
        ]
        valid_keys = {str(c.id) for c in categories}
        if select_id is not None:
            self._category.value = str(select_id)
        elif self._category.value not in valid_keys:
            self._category.value = None
        self._safe_update(self._category)

    def _commit(self, item: str, amount: float) -> None:
        category_id = int(self._category.value) if self._category.value else None
        account_id = int(self._account.value)
        note = (self._note.value or "").strip() or None

        self._transactions.add(
            Transaction(
                id=None,
                item=item,
                category_id=category_id,
                amount=amount,
                account_id=account_id,
                image_path=self._image_path,
                note=note,
            )
        )

        account = self._accounts.get(account_id)
        account_name = account.name if account else "account"
        self._feedback.value = (
            f"Recorded {format_currency(amount, self._currency)} for “{item}” "
            f"from {account_name}."
        )
        self._feedback.color = ft.Colors.GREEN_700
        self._feedback.visible = True

        # Reset the entry fields, keep the chosen account for the next item.
        self._item.value = ""
        self._amount.value = ""
        self._note.value = ""
        self._set_image(None)
        self._safe_update(self.control)

    # --- image attachment ----------------------------------------------------
    async def _on_attach_image(self, _: ft.ControlEvent) -> None:
        try:
            files = await self._picker.pick_files(
                dialog_title="Choose receipt image",
                file_type=ft.FilePickerFileType.IMAGE,
                allow_multiple=False,
            )
        except Exception as exc:  # picker unavailable on some platforms
            log.warning("Image pick failed: %s", exc)
            return
        if not files:
            return
        picked = files[0]
        src = getattr(picked, "path", None)
        if not src:
            log.warning("Picked image has no accessible path")
            return
        try:
            ext = Path(getattr(picked, "name", None) or src).suffix or ".jpg"
            dest = self._images_dir / f"{uuid.uuid4().hex}{ext}"
            shutil.copyfile(src, dest)
        except OSError as exc:
            log.warning("Could not copy image: %s", exc)
            return
        log.info("Attached image %s", dest.name)
        self._set_image(str(dest))

    async def _on_capture_image(self, _: ft.ControlEvent) -> None:
        # Camera is a Flutter-backed extension: it only works in the installed
        # APK, not the live-preview companion app or desktop. Fail soft elsewhere.
        try:
            import flet_camera as fc
            import flet_permission_handler as fph
        except Exception as exc:  # extension not present
            log.warning("flet_camera unavailable: %s", exc)
            self._show_camera_message(
                "Camera isn't available here — it works in the installed app."
            )
            return

        if not await self._ensure_camera_permission(fph):
            return

        try:
            camera = fc.Camera(preview_enabled=True, expand=True)
        except Exception as exc:
            log.warning("Camera control failed to start: %s", exc)
            self._show_camera_message(
                "Camera couldn't start — it works in the installed app."
            )
            return

        status = ft.Text("Starting camera…", size=12, color=ft.Colors.GREY_400)

        async def capture(_: ft.ControlEvent) -> None:
            try:
                data = await camera.take_picture()
            except Exception as exc:
                log.warning("take_picture failed: %s", exc)
                status.value = "Capture failed. Try again."
                self._safe_update(status)
                return
            if not data:
                return
            try:
                dest = self._images_dir / f"{uuid.uuid4().hex}.jpg"
                dest.write_bytes(data)
            except OSError as exc:
                log.warning("Could not save captured image: %s", exc)
                self._page.pop_dialog()
                return
            log.info("Captured image %s", dest.name)
            self._page.pop_dialog()
            self._set_image(str(dest))

        capture_btn = ft.FilledButton(
            content="Capture", icon=ft.Icons.CAMERA, disabled=True, on_click=capture
        )
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Take a photo"),
            content=ft.Container(
                width=360,
                height=520,
                content=ft.Column(
                    spacing=8,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    controls=[
                        ft.Container(
                            content=camera,
                            expand=True,
                            alignment=ft.Alignment.CENTER,
                            bgcolor=ft.Colors.BLACK,
                            border_radius=8,
                        ),
                        status,
                    ],
                ),
            ),
            actions=[
                ft.TextButton(content="Cancel", on_click=lambda _: self._page.pop_dialog()),
                capture_btn,
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

        # The camera must be enumerated and initialized AFTER the control mounts;
        # only then can take_picture() work and the preview render.
        try:
            await asyncio.sleep(0.3)  # let the control mount on the client
            cameras = await camera.get_available_cameras()
            if not cameras:
                status.value = "No camera found on this device."
                self._safe_update(status)
                return
            back = next(
                (c for c in cameras if c.lens_direction == fc.CameraLensDirection.BACK),
                cameras[0],
            )
            await camera.initialize(
                description=back,
                resolution_preset=fc.ResolutionPreset.HIGH,
                enable_audio=False,  # photos only -> no microphone permission needed
            )
            status.value = ""
            capture_btn.disabled = False
            self._safe_update(status)
            self._safe_update(capture_btn)
        except Exception as exc:
            log.warning("Camera init failed: %s", exc)
            status.value = "Couldn't start the camera."
            self._safe_update(status)

    async def _ensure_camera_permission(self, fph) -> bool:
        try:
            if self._perm_handler is None:
                self._perm_handler = fph.PermissionHandler()
                self._page.services.append(self._perm_handler)
            status = await self._perm_handler.request(fph.Permission.CAMERA)
        except Exception as exc:  # desktop/preview: let the camera attempt proceed
            log.warning("Camera permission request failed: %s", exc)
            return True
        if status in (
            fph.PermissionStatus.GRANTED,
            fph.PermissionStatus.LIMITED,
            None,
        ):
            return True
        self._show_camera_message(
            "Camera permission was denied. Enable it in the app settings."
        )
        return False

    def _show_camera_message(self, message: str) -> None:
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Camera"),
            content=ft.Text(message),
            actions=[
                ft.FilledButton(content="OK", on_click=lambda _: self._page.pop_dialog())
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dialog)

    def _set_image(self, path: Optional[str]) -> None:
        self._image_path = path
        self._thumb.src = path
        self._thumb.visible = bool(path)
        self._clear_image_btn.visible = bool(path)
        self._thumb_row.visible = bool(path)
        self._safe_update(self._image_row)

    def _clear_image(self) -> None:
        self._set_image(None)

    # --- helpers -------------------------------------------------------------
    def _clear_errors(self) -> None:
        for field in (self._item, self._amount, self._account, self._category):
            field.error_text = None
        self._feedback.visible = False

    def _safe_update(self, control: ft.Control) -> None:
        try:
            control.update()
        except Exception:
            pass  # not attached to the page yet
