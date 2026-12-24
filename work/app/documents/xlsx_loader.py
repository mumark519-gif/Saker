"""Excel workbooks as text: each sheet as CSV rows, with the values the cells show (formula results, not formulas)."""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, time

MAX_ROWS = 5_000  # per sheet, for reading and search; the whole file is still on the cloud computer for code
MAX_COLUMNS = 60


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time(0) else value.isoformat(sep=" ", timespec="minutes")
    if isinstance(value, (date, time)):
        return value.isoformat()
    return str(value)


def load_xlsx(filepath: str) -> dict:
    from openpyxl import load_workbook

    workbook = load_workbook(filepath, read_only=True, data_only=True)
    sheets = []
    try:
        for sheet in workbook.worksheets:
            out = io.StringIO()
            writer = csv.writer(out, lineterminator="\n")
            total = 0
            for row in sheet.iter_rows(values_only=True):
                cells = [_cell(v) for v in row[:MAX_COLUMNS]]
                while cells and not cells[-1]:
                    cells.pop()
                if not cells:
                    continue
                total += 1
                if total <= MAX_ROWS:
                    writer.writerow(cells)
            text = out.getvalue().strip()
            if total > MAX_ROWS:
                text += f"\n[{total} rows in all; the first {MAX_ROWS} are shown. Use code on the file for the rest.]"
            sheets.append({"name": sheet.title, "rows": total, "text": text})
    finally:
        workbook.close()
    content = "\n\n".join(f"[Sheet: {s['name']}, {s['rows']} rows]\n{s['text']}" for s in sheets if s["text"])
    return {"type": "xlsx", "content": content, "sheets": sheets,
            "metadata": {"sheet_count": len(sheets), "sheets": [s["name"] for s in sheets]}}
