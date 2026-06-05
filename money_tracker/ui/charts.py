"""Hand-drawn charts shared by the dashboard and reports.

Flet 0.85 ships no chart controls, so a category **donut** is drawn with
``flet.canvas`` (stroked arcs = a ring) and the **bar chart** from plain
Containers. Both work in the real APK. Callers pass a ``money`` formatter so the
charts stay currency-agnostic.
"""

from __future__ import annotations

import math
from typing import Callable, List, Sequence, Tuple

import flet as ft
import flet.canvas as cv
from flet.controls.painting import Paint

# Slice palette: top categories + a trailing grey for the folded "Other".
PIE_COLORS = [
    ft.Colors.GREEN_400,
    ft.Colors.BLUE_400,
    ft.Colors.ORANGE_400,
    ft.Colors.PURPLE_400,
    ft.Colors.TEAL_400,
    ft.Colors.GREY_400,
]
PIE_TOP_N = 5
PIE_HOLE = 0.55  # inner radius as a fraction of the outer

Series = Sequence[Tuple[str, float]]
Money = Callable[[float], str]


def group_slices(totals: Series, top_n: int = PIE_TOP_N) -> List[Tuple[str, float]]:
    """Keep the top N categories; fold the remainder into a single 'Other'."""
    if len(totals) <= top_n:
        return list(totals)
    head = list(totals[:top_n])
    other = sum(amount for _, amount in totals[top_n:])
    if other > 0:
        head.append(("Other", other))
    return head


def donut_shapes(
    slices: Series, grand: float, size: float, hole: float = PIE_HOLE
) -> List[cv.Shape]:
    """Build the ring arcs for a donut of the given pixel ``size``."""
    outer = size / 2
    inner = outer * hole
    thickness = outer - inner
    mid_r = (outer + inner) / 2  # arc centerline
    box = size / 2 - mid_r  # inset so the stroked ring fits the canvas
    side = mid_r * 2
    shapes: List[cv.Shape] = []
    start = -math.pi / 2  # 12 o'clock
    for (_, amount), color in zip(slices, PIE_COLORS):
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
    name: str, amount: float, fraction: float, color: str, money: Money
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
            ft.Text(
                f"{int(round(fraction * 100))}%", size=12, color=ft.Colors.GREY_600
            ),
            ft.Text(money(amount), size=12, weight=ft.FontWeight.W_600),
        ],
    )


def render_donut(
    canvas: cv.Canvas,
    legend: ft.Column,
    totals: Series,
    money: Money,
    *,
    size: float,
    empty_text: str = "No spending in range.",
) -> None:
    """Fill ``canvas.shapes`` and ``legend.controls`` from category totals
    ``[(name, amount), ...]`` (already sorted desc). Mutates both controls."""
    slices = group_slices(totals)
    if not slices:
        canvas.shapes = []
        legend.controls = [ft.Text(empty_text, size=12, color=ft.Colors.GREY_500)]
        return
    grand = sum(amount for _, amount in slices)
    canvas.shapes = donut_shapes(slices, grand, size)
    legend.controls = [
        _legend_row(name, amount, amount / grand, color, money)
        for (name, amount), color in zip(slices, PIE_COLORS)
    ]


def bar_chart(
    series: Series,
    money: Money,
    *,
    height: float = 120,
    bar_width: float = 7,
    bar_color: str = ft.Colors.GREEN_400,
    empty_text: str = "No spending in range.",
) -> ft.Control:
    """A simple vertical bar chart from ``[(label, value), ...]``. Each bar shows
    its exact value as a tooltip; labels render under the bars."""
    if not series:
        return ft.Text(empty_text, size=12, color=ft.Colors.GREY_500)
    max_value = max((value for _, value in series), default=0.0)
    columns: List[ft.Control] = []
    for label, value in series:
        bar_h = max(2, (value / max_value) * (height - 6)) if max_value > 0 else 2
        columns.append(
            ft.Column(
                expand=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=4,
                controls=[
                    ft.Container(
                        height=height,
                        alignment=ft.Alignment.BOTTOM_CENTER,
                        content=ft.Container(
                            width=bar_width,
                            height=bar_h,
                            bgcolor=bar_color,
                            border_radius=3,
                            tooltip=f"{label}: {money(value)}",
                        ),
                    ),
                    ft.Text(
                        label,
                        size=9,
                        color=ft.Colors.GREY_500,
                        max_lines=1,
                        no_wrap=True,
                    ),
                ],
            )
        )
    return ft.Row(vertical_alignment=ft.CrossAxisAlignment.END, controls=columns)
