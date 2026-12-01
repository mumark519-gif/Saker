from __future__ import annotations

import csv


def load_csv(filepath: str):
    rows: list[dict[str, str]] = []

    with open(filepath, "r", encoding="utf-8-sig", newline="") as file:
        sample = file.read(4096)
        file.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample) if sample.strip() else csv.excel
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(file, dialect=dialect)

        for row_number, row in enumerate(reader, start=1):
            rows.append(
                {
                    "row": str(row_number),
                    "text": " | ".join(
                        f"{key}: {value}"
                        for key, value in row.items()
                        if value not in {None, ""}
                    ),
                }
            )

    return {
        "type": "csv",
        "rows": rows,
        "metadata": {
            "row_count": len(rows),
        },
    }
