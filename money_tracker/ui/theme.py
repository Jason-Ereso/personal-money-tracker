"""Theme definitions. Seeded from a money-green for a cohesive Material palette."""

from __future__ import annotations

import flet as ft

SEED_COLOR = ft.Colors.GREEN


def build_theme() -> ft.Theme:
    return ft.Theme(
        color_scheme_seed=SEED_COLOR,
        # Hide the scrollbar everywhere; content still scrolls by drag/fling.
        scrollbar_theme=ft.ScrollbarTheme(
            thickness=0,
            thumb_visibility=False,
            track_visibility=False,
            thumb_color={
                ft.ControlState.DEFAULT: ft.Colors.TRANSPARENT,
                ft.ControlState.HOVERED: ft.Colors.TRANSPARENT,
                ft.ControlState.DRAGGED: ft.Colors.TRANSPARENT,
            },
        ),
    )


def to_theme_mode(value: str) -> ft.ThemeMode:
    return {
        "light": ft.ThemeMode.LIGHT,
        "dark": ft.ThemeMode.DARK,
        "system": ft.ThemeMode.SYSTEM,
    }.get(value, ft.ThemeMode.SYSTEM)
