"""Minimal dependency-free PDF writer for simple text tables.

Produces a valid multi-page PDF using the base-14 Courier font (monospace, so
columns line up), with no third-party library — keeping the Android build
pure-Python. Text is encoded as Latin-1 (unmappable characters become '?').
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Sequence, Tuple

_PAGE_W, _PAGE_H = 612, 792  # US Letter, points
_LEFT, _TOP, _BOTTOM = 40, 752, 48
_LINE_H = 12
_DEFAULT_WIDTHS = [10, 22, 12, 14, 12, 22]  # per-column character widths


def _esc(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _enc(text: str) -> str:
    return text.encode("latin-1", "replace").decode("latin-1")


def _fmt_row(cells: Sequence, widths: Sequence[int]) -> str:
    out = []
    for cell, w in zip(cells, widths):
        s = _enc(str(cell))
        if len(s) > w:
            s = s[: max(1, w - 1)] + "."
        out.append(s.ljust(w))
    return " ".join(out)


def write_table_pdf(
    dest: Path,
    title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence],
    subtitle: str = "",
    widths: Sequence[int] | None = None,
) -> Path:
    widths = list(widths or _DEFAULT_WIDTHS[: len(headers)])
    header_line = _fmt_row(headers, widths)
    body_lines = [_fmt_row(r, widths) for r in rows]

    # Lay lines out into pages. Each tuple is (kind, text); kind drives font size.
    capacity = int((_TOP - _BOTTOM) / _LINE_H)
    pages: List[List[Tuple[str, str]]] = []
    idx = 0
    first = True
    while True:
        page: List[Tuple[str, str]] = []
        if first:
            page.append(("TITLE", title))
            if subtitle:
                page.append(("SUB", subtitle))
            page.append(("GAP", ""))
        page.append(("HEAD", header_line))
        room = capacity - len(page)
        chunk = body_lines[idx : idx + room]
        page.extend(("ROW", ln) for ln in chunk)
        pages.append(page)
        idx += len(chunk)
        first = False
        if idx >= len(body_lines) or not chunk and room <= 0:
            break
    pages = pages or [[("TITLE", title), ("HEAD", header_line)]]

    content_streams = [_page_content(page) for page in pages]
    return _assemble(dest, content_streams)


def _page_content(page: List[Tuple[str, str]]) -> str:
    parts = ["BT"]
    y = _TOP
    for kind, text in page:
        if kind == "GAP":
            y -= _LINE_H
            continue
        size = 14 if kind == "TITLE" else 10 if kind == "SUB" else 9
        parts.append(
            f"/F1 {size} Tf 1 0 0 1 {_LEFT} {y:.0f} Tm ({_esc(text)}) Tj"
        )
        y -= 18 if kind == "TITLE" else _LINE_H
    parts.append("ET")
    return "\n".join(parts)


def _assemble(dest: Path, content_streams: List[str]) -> Path:
    # Object numbering: 1=Catalog, 2=Pages, 3=Font, then page/content pairs.
    n_pages = len(content_streams)
    page_obj_ids = [4 + 2 * i for i in range(n_pages)]
    content_obj_ids = [5 + 2 * i for i in range(n_pages)]

    objects: List[Tuple[int, bytes]] = []
    objects.append((1, b"<< /Type /Catalog /Pages 2 0 R >>"))
    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(
        (2, f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode("latin-1"))
    )
    objects.append(
        (3, b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    )
    for i in range(n_pages):
        page_dict = (
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {_PAGE_W} {_PAGE_H}] "
            f"/Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {content_obj_ids[i]} 0 R >>"
        )
        objects.append((page_obj_ids[i], page_dict.encode("latin-1")))
        stream = content_streams[i].encode("latin-1")
        obj = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream"
        )
        objects.append((content_obj_ids[i], obj))

    objects.sort(key=lambda o: o[0])
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for obj_id, body in objects:
        offsets[obj_id] = len(out)
        out += f"{obj_id} 0 obj\n".encode("latin-1") + body + b"\nendobj\n"

    xref_pos = len(out)
    max_id = max(offsets)
    out += f"xref\n0 {max_id + 1}\n".encode("latin-1")
    out += b"0000000000 65535 f \n"
    for obj_id in range(1, max_id + 1):
        out += f"{offsets[obj_id]:010d} 00000 n \n".encode("latin-1")
    out += (
        f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode("latin-1")

    dest.write_bytes(bytes(out))
    return dest
