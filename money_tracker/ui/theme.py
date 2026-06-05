"""Theme definitions. Seeded from a money-green for a cohesive Material palette."""

from __future__ import annotations

import flet as ft

SEED_COLOR = ft.Colors.GREEN


def build_theme() -> ft.Theme:
    return ft.Theme(color_scheme_seed=SEED_COLOR)


def to_theme_mode(value: str) -> ft.ThemeMode:
    return {
        "light": ft.ThemeMode.LIGHT,
        "dark": ft.ThemeMode.DARK,
        "system": ft.ThemeMode.SYSTEM,
    }.get(value, ft.ThemeMode.SYSTEM)
