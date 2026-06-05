"""Export filtered expense rows to CSV / JSON / HTML / XLSX / PDF.

CSV, JSON and HTML use only the standard library; XLSX uses pure-Python
``openpyxl``; PDF uses the in-house :mod:`money_tracker.services.pdf` writer.
Nothing here pulls a native dependency, so the Android build stays clean.
"""

from __future__ import annotations

import csv
import html
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Sequence

from money_tracker.services.pdf import write_table_pdf

log = logging.getLogger(__name__)

COLUMNS = ["date", "type", "item", "category", "account", "amount", "note"]
HEADERS = ["Date", "Type", "Item", "Category", "Account", "Amount", "Note"]

# format key -> file extension
FORMATS = {
    "csv": "csv",
    "json": "json",
    "html": "html",
    "excel": "xlsx",
    "pdf": "pdf",
}


def _row_values(row: Dict[str, Any]) -> List[str]:
    return [
        str(row.get("date", "")),
        str(row.get("type", "")),
        str(row.get("item", "")),
        str(row.get("category", "")),
        str(row.get("account", "")),
        f"{float(row.get('amount', 0)):.2f}",
        str(row.get("note", "")),
    ]


def export(
    fmt: str,
    rows: Sequence[Dict[str, Any]],
    dest: Path,
    currency: str = "",
    summary: Dict[str, Any] | None = None,
) -> Path:
    summary = summary or {}
    fmt = fmt.lower()
    if fmt == "csv":
        return _csv(rows, dest)
    if fmt == "json":
        return _json(rows, dest, currency, summary)
    if fmt == "html":
        return _html(rows, dest, currency, summary)
    if fmt == "excel":
        return _xlsx(rows, dest, currency, summary)
    if fmt == "pdf":
        return _pdf(rows, dest, currency, summary)
    raise ValueError(f"Unknown export format: {fmt}")


def _csv(rows: Sequence[Dict[str, Any]], dest: Path) -> Path:
    with open(dest, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADERS)
        for row in rows:
            writer.writerow(_row_values(row))
    log.info("Exported CSV: %s (%d rows)", dest.name, len(rows))
    return dest


def _json(
    rows: Sequence[Dict[str, Any]], dest: Path, currency: str, summary: Dict[str, Any]
) -> Path:
    payload = {
        "currency": currency,
        "summary": summary,
        "transactions": [
            {k: row.get(k) for k in COLUMNS} for row in rows
        ],
    }
    dest.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    log.info("Exported JSON: %s (%d rows)", dest.name, len(rows))
    return dest


def _subtitle(currency: str, summary: Dict[str, Any]) -> str:
    bits = []
    if summary.get("start") or summary.get("end"):
        bits.append(f"{summary.get('start', '…')} to {summary.get('end', '…')}")
    bits.append(f"{summary.get('count', 0)} items")
    total = summary.get("total", 0.0)
    bits.append(f"Total {currency} {total:,.2f}".strip())
    if summary.get("account"):
        bits.append(f"Account: {summary['account']}")
    if summary.get("category"):
        bits.append(f"Category: {summary['category']}")
    return "  ·  ".join(bits)


def _html(
    rows: Sequence[Dict[str, Any]], dest: Path, currency: str, summary: Dict[str, Any]
) -> Path:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in HEADERS)
    body_rows = []
    for row in rows:
        cells = "".join(f"<td>{html.escape(v)}</td>" for v in _row_values(row))
        body_rows.append(f"<tr>{cells}</tr>")
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Activity Report</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 24px; color: #1a1a1a; }}
  h1 {{ margin: 0 0 4px; }}
  .summary {{ color: #555; margin-bottom: 16px; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ border: 1px solid #ddd; padding: 6px 10px; text-align: left; font-size: 14px; }}
  th {{ background: #f3f4f6; }}
  td:nth-child(5) {{ text-align: right; font-variant-numeric: tabular-nums; }}
  tr:nth-child(even) {{ background: #fafafa; }}
</style></head>
<body>
  <h1>Activity Report</h1>
  <div class="summary">{html.escape(_subtitle(currency, summary))}</div>
  <table><thead><tr>{head}</tr></thead><tbody>{''.join(body_rows)}</tbody></table>
</body></html>"""
    dest.write_text(doc, encoding="utf-8")
    log.info("Exported HTML: %s (%d rows)", dest.name, len(rows))
    return dest


def _xlsx(
    rows: Sequence[Dict[str, Any]], dest: Path, currency: str, summary: Dict[str, Any]
) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Expenses"

    ws.append(["Expense Report"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([_subtitle(currency, summary)])
    ws.append([])
    header_row = ws.max_row + 1
    ws.append(HEADERS)
    for cell in ws[header_row]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append(
            [
                row.get("date", ""),
                row.get("type", ""),
                row.get("item", ""),
                row.get("category", ""),
                row.get("account", ""),
                round(float(row.get("amount", 0)), 2),
                row.get("note", ""),
            ]
        )
    widths = [12, 13, 26, 14, 16, 12, 28]
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = width
    wb.save(dest)
    log.info("Exported XLSX: %s (%d rows)", dest.name, len(rows))
    return dest


def _pdf(
    rows: Sequence[Dict[str, Any]], dest: Path, currency: str, summary: Dict[str, Any]
) -> Path:
    write_table_pdf(
        dest,
        title="Activity Report",
        headers=HEADERS,
        rows=[_row_values(row) for row in rows],
        subtitle=_subtitle(currency, summary),
        widths=[10, 12, 20, 10, 12, 10, 16],  # 7 columns incl. Type
    )
    log.info("Exported PDF: %s (%d rows)", dest.name, len(rows))
    return dest
