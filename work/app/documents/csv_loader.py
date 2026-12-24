from __future__ import annotations

import csv
import io

from app.documents.txt_loader import decode_text


def load_csv(filepath: str):
    """A CSV or TSV table, one searchable line per row ("column: value | ..."), in any common encoding."""
    with open(filepath, "rb") as raw:
        text = decode_text(raw.read())
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample) if sample.strip() else csv.excel
    except csv.Error:
        dialect = csv.excel_tab if filepath.lower().endswith(".tsv") else csv.excel
    reader = csv.DictReader(io.StringIO(text, newline=""), dialect=dialect)

    rows: list[dict[str, str]] = []
    for row_number, row in enumerate(reader, start=1):
        rows.append(
            {
                "row": str(row_number),
                "text": " | ".join(f"{key}: {value}" for key, value in row.items() if value not in {None, ""}),
            }
        )

    return {
        "type": "csv",
        "rows": rows,
        "metadata": {
            "row_count": len(rows),
        },
    }
