"""Admin Console: a terminal-style, live view of the app's logs.

Subscribes to the ring-buffer logging handler and renders each record as a
colour-coded monospace line, with level filtering, clear and copy.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

import flet as ft

from money_tracker.core.log_buffer import LogEntry, RingBufferHandler

log = logging.getLogger(__name__)

_LEVEL_COLORS = {
    "DEBUG": ft.Colors.GREY_500,
    "INFO": ft.Colors.GREEN_300,
    "WARNING": ft.Colors.AMBER_400,
    "ERROR": ft.Colors.RED_400,
    "CRITICAL": ft.Colors.RED_700,
}
_LEVELS = ["ALL", "DEBUG", "INFO", "WARNING", "ERROR"]
_LEVEL_ORDER = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}


class ConsoleView:
    def __init__(self, page: ft.Page, ring: Optional[RingBufferHandler]) -> None:
        self._page = page
        self._ring = ring
        self._min_level = 0  # ALL
        self._unsubscribe: Callable[[], None] = lambda: None

        self._list = ft.ListView(expand=True, spacing=1, auto_scroll=True, padding=12)
        self._level_filter = ft.Dropdown(
            value="ALL",
            width=150,
            options=[ft.dropdown.Option(level) for level in _LEVELS],
            on_select=self._on_filter_change,
        )

        # Title on its own line; the filter + actions sit on a second row so a
        # narrow phone screen never wraps the heading.
        toolbar = ft.Column(
            spacing=8,
            controls=[
                ft.Text(
                    "Admin Console",
                    size=20,
                    weight=ft.FontWeight.BOLD,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                ft.Row(
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        self._level_filter,
                        ft.Container(expand=True),
                        ft.IconButton(
                            icon=ft.Icons.CONTENT_COPY,
                            tooltip="Copy",
                            on_click=self._on_copy,
                        ),
                        ft.IconButton(
                            icon=ft.Icons.DELETE_OUTLINE,
                            tooltip="Clear",
                            on_click=self._on_clear,
                        ),
                    ],
                ),
            ],
        )
        console_box = ft.Container(
            content=self._list,
            bgcolor=ft.Colors.BLACK,
            border_radius=8,
            expand=True,
        )
        self.control = ft.Column(spacing=12, expand=True, controls=[toolbar, console_box])

        self._populate()
        if ring is not None:
            self._unsubscribe = ring.subscribe(self._on_log)

    # --- rendering -----------------------------------------------------------
    def _line(self, entry: LogEntry) -> ft.Text:
        return ft.Text(
            entry.formatted(),
            font_family="monospace",
            size=12,
            color=_LEVEL_COLORS.get(entry.level, ft.Colors.WHITE),
            selectable=True,
        )

    def _passes(self, entry: LogEntry) -> bool:
        return entry.level_no >= self._min_level

    def _populate(self) -> None:
        self._list.controls.clear()
        if self._ring is not None:
            self._list.controls.extend(
                self._line(entry)
                for entry in self._ring.snapshot()
                if self._passes(entry)
            )
        self._safe_update(self._list)

    # --- events --------------------------------------------------------------
    def _on_log(self, entry: LogEntry) -> None:
        if self._passes(entry):
            self._list.controls.append(self._line(entry))
            self._safe_update(self._list)

    def _on_filter_change(self, _: ft.ControlEvent) -> None:
        selected = self._level_filter.value or "ALL"
        self._min_level = 0 if selected == "ALL" else _LEVEL_ORDER.get(selected, 0)
        self._populate()

    def _on_clear(self, _: ft.ControlEvent) -> None:
        if self._ring is not None:
            self._ring.clear()
        self._list.controls.clear()
        self._safe_update(self._list)
        log.info("Console cleared")

    async def _on_copy(self, _: ft.ControlEvent) -> None:
        text = "\n".join(c.value for c in self._list.controls if isinstance(c, ft.Text))
        try:
            # clipboard.set is async in Flet 0.85 — it must be awaited or it
            # silently no-ops (the bug this fixes).
            await self._page.clipboard.set(text)
            log.info("Copied %d console line(s) to clipboard", len(self._list.controls))
        except Exception as exc:  # platform dependent
            log.warning("Clipboard copy failed: %s", exc)

    # --- lifecycle -----------------------------------------------------------
    def refresh(self) -> None:
        self._populate()

    def dispose(self) -> None:
        self._unsubscribe()

    def _safe_update(self, control: ft.Control) -> None:
        try:
            control.update()
        except Exception:
            # Control may not be attached to the page yet (first build).
            pass
