"""Reusable 'coming soon' view for screens not yet implemented.

Each real feature screen will replace its placeholder. Kept deliberately tiny so
the navigation shell and overall structure can be exercised end-to-end first.
"""

from __future__ import annotations

import flet as ft


class PlaceholderView:
    def __init__(self, title: str, icon: str, note: str = "") -> None:
        self.control = ft.Container(
            expand=True,
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=12,
                controls=[
                    ft.Icon(icon, size=56, color=ft.Colors.GREY_500),
                    ft.Text(title, size=22, weight=ft.FontWeight.BOLD),
                    ft.Text(
                        note or "Coming soon",
                        color=ft.Colors.GREY_500,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
            ),
        )

    def refresh(self) -> None:  # uniform view interface
        pass
