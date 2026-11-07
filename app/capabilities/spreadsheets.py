from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


class SpreadsheetCapability:
    """Inspect common spreadsheet/CSV artifacts without loading them into memory wholesale."""

    def inspect(self, path: str, *, max_rows: int = 1000) -> dict:
        target = Path(path).expanduser().resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))

        suffix = target.suffix.lower()
        if suffix == ".csv":
            with target.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.reader(handle)
                rows = []
                for index, row in enumerate(reader):
                    if index >= max_rows:
                        break
                    rows.append(row)
            return {
                "type": "csv",
                "path": str(target),
                "rows": len(rows),
                "columns": max((len(row) for row in rows), default=0),
                "sample": rows[:10],
                "truncated": len(rows) >= max_rows,
            }

        if suffix in {".xlsx", ".xlsm"}:
            import openpyxl

            wb = openpyxl.load_workbook(target, read_only=True, data_only=True)
            try:
                return {
                    "type": "excel",
                    "path": str(target),
                    "sheets": wb.sheetnames,
                    "rows": {name: wb[name].max_row for name in wb.sheetnames},
                    "columns": {name: wb[name].max_column for name in wb.sheetnames},
                }
            finally:
                wb.close()

        raise ValueError("Supported spreadsheet formats are CSV, XLSX and XLSM.")

    def create(
        self,
        sheets: list[dict[str, Any]],
        output_path: str,
        *,
        approved: bool = False,
    ) -> str:
        """Create a bounded workbook from explicit cells and formulas."""
        if not approved:
            raise PermissionError("Creating files requires an authorized Work step.")
        if not isinstance(sheets, list) or not 1 <= len(sheets) <= 20:
            raise ValueError("A workbook requires between 1 and 20 sheets.")
        import openpyxl
        from openpyxl.styles import Font, PatternFill

        workbook = openpyxl.Workbook()
        workbook.remove(workbook.active)
        used: set[str] = set()
        for index, spec in enumerate(sheets):
            raw_title = str(spec.get("title") or f"Sheet {index + 1}")[:31]
            title = raw_title
            suffix = 2
            while title.casefold() in used:
                marker = f" {suffix}"
                title = f"{raw_title[:31-len(marker)]}{marker}"
                suffix += 1
            used.add(title.casefold())
            rows = spec.get("rows")
            if not isinstance(rows, list) or len(rows) > 10_000:
                raise ValueError("Each sheet must contain at most 10,000 rows.")
            sheet = workbook.create_sheet(title)
            for row_index, raw_row in enumerate(rows, start=1):
                if not isinstance(raw_row, list) or len(raw_row) > 200:
                    raise ValueError("Each spreadsheet row must contain at most 200 cells.")
                for column_index, raw_value in enumerate(raw_row, start=1):
                    if raw_value is not None and not isinstance(raw_value, (str, int, float, bool)):
                        raise ValueError("Spreadsheet cells must be strings, numbers, booleans, formulas or null.")
                    value = raw_value
                    if isinstance(value, str):
                        if len(value) > 32_000:
                            raise ValueError("Spreadsheet cell text is too long.")
                        lowered = value.casefold()
                        if value.startswith("=") and any(
                            marker in lowered for marker in ("http://", "https://", "webservice(", "hyperlink(", "[")
                        ):
                            raise ValueError("External-link spreadsheet formulas are not allowed.")
                    sheet.cell(row=row_index, column=column_index, value=value)
            if rows:
                sheet.freeze_panes = "A2"
                for cell in sheet[1]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="153A5B")
                for column in sheet.columns:
                    width = min(45, max(10, max(len(str(cell.value or "")) for cell in column) + 2))
                    sheet.column_dimensions[column[0].column_letter].width = width
            sheet.auto_filter.ref = sheet.dimensions
        target = Path(output_path).expanduser().resolve()
        if target.suffix.lower() != ".xlsx":
            raise ValueError("Generated workbooks must use the .xlsx extension.")
        target.parent.mkdir(parents=True, exist_ok=True)
        workbook.save(target)
        workbook.close()
        return str(target)
