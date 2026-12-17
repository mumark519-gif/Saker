"""A look inside a file Saker made, shown beside the task like Claude's side panel, without downloading it.

Returns a small self-contained HTML page (no scripts; the app shows it in a sandboxed frame) for spreadsheets,
Word documents, PowerPoint decks, CSV, Markdown, text and code. PDFs, pictures, video and audio are shown by the
browser itself, so they get no page here.
"""
from __future__ import annotations

import base64
import csv
import html
import io
import json
from pathlib import Path

NATIVE = {".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image", ".webp": "image",
          ".mp4": "video", ".webm": "video", ".mov": "video", ".mp3": "audio", ".wav": "audio", ".m4a": "audio"}
TEXT = {".txt", ".log", ".py", ".js", ".ts", ".tsx", ".jsx", ".css", ".html", ".htm", ".json", ".yaml", ".yml",
        ".xml", ".sql", ".sh", ".toml", ".ini", ".java", ".c", ".cpp", ".go", ".rs", ".rb", ".php", ".swift", ".kt"}
MAX_ROWS, MAX_COLS, MAX_TEXT = 500, 40, 400_000

STYLE = """<style>
:root{color-scheme:light dark}
body{margin:0;padding:18px 20px 40px;font:14px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;background:#faf9f5;color:#1f1e1d}
@media (prefers-color-scheme:dark){body{background:#1f1e1d;color:#f2f0ea}th,.rh{background:#2b2a28!important;color:#b9b6ae!important}
 td,th{border-color:#3a3936!important}.slide{background:#262624!important;border-color:#3a3936!important}pre{background:#262624!important}}
h1,h2,h3{line-height:1.25}h2.tab{font-size:13px;color:#6b6963;margin:18px 0 6px}
table{border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:13px}
td,th{border:1px solid #e3e1da;padding:4px 8px;white-space:nowrap;max-width:420px;overflow:hidden;text-overflow:ellipsis;vertical-align:top}
th,.rh{background:#f0eee8;color:#6b6963;font-weight:500}td.n{text-align:right}
.doc{max-width:760px;margin:auto}.doc table td{white-space:normal}
.slides{display:grid;gap:18px;max-width:960px;margin:auto}
.slide{position:relative;aspect-ratio:16/9;background:#fff;border:1px solid #e3e1da;border-radius:10px;overflow:hidden;container-type:inline-size}
.slide .s{position:absolute;overflow:hidden;font-size:1.6cqw;line-height:1.25;white-space:pre-wrap}
.slide .s img{width:100%;height:100%;object-fit:contain}.slide .chart{display:grid;place-items:center;border:1px dashed #b9b6ae;border-radius:6px;color:#6b6963}
.slide .num{position:absolute;right:8px;bottom:6px;font-size:11px;color:#6b6963}
pre{background:#f0eee8;padding:14px;border-radius:8px;overflow:auto;font:12.5px/1.5 ui-monospace,Menlo,Consolas,monospace;white-space:pre-wrap}
.more{color:#6b6963;font-size:12px;margin-top:8px}
</style>"""


def kind_of(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in NATIVE:
        return NATIVE[suffix]
    if suffix in {".xlsx", ".xlsm", ".csv", ".tsv", ".docx", ".pptx", ".md", ".markdown"} or suffix in TEXT:
        return "page"
    return "none"


def page(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        body = _spreadsheet(path)
    elif suffix in {".csv", ".tsv"}:
        body = _csv(path, "\t" if suffix == ".tsv" else ",")
    elif suffix == ".docx":
        body = _docx(path)
    elif suffix == ".pptx":
        body = _pptx(path)
    elif suffix in {".md", ".markdown"}:
        import markdown as md

        body = "<div class='doc'>" + md.markdown(html.escape(_read(path)), extensions=["tables", "sane_lists", "fenced_code"]) + "</div>"
    else:
        text = _read(path)
        if suffix == ".json":
            try:
                text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
            except ValueError:
                pass
        body = f"<pre>{html.escape(text)}</pre>"
    return f"<!doctype html><html><head><meta charset='utf-8'>{STYLE}</head><body>{body}</body></html>"


def _read(path: Path) -> str:
    return path.read_bytes()[:MAX_TEXT].decode("utf-8", errors="replace")


def _number(value: str) -> bool:
    try:
        float(value.replace(",", ""))
        return value.strip() != ""
    except ValueError:
        return False


def _grid(rows: list[list[str]], *, headers: bool = True) -> str:
    width = min(MAX_COLS, max((len(r) for r in rows), default=0))
    if not width:
        return "<p class='more'>This sheet is empty.</p>"
    from app.services.live_files import col_name

    out = ["<table><tr><th></th>" + "".join(f"<th>{col_name(c)}</th>" for c in range(width)) + "</tr>"]
    for n, row in enumerate(rows[:MAX_ROWS]):
        cells = "".join(f"<td class='{'n' if _number(v) else ''}'>{html.escape(v)}</td>"
                        for v in (row + [""] * width)[:width])
        out.append(f"<tr><td class='rh'>{n + 1}</td>{cells}</tr>")
    out.append("</table>")
    if len(rows) > MAX_ROWS:
        out.append(f"<p class='more'>Showing the first {MAX_ROWS} of {len(rows)} rows. Download it to see the rest.</p>")
    return "".join(out)


def _spreadsheet(path: Path) -> str:
    """Values as Excel would show them: Saker's files are written without cached results, so formulas are worked
    out here with the same engine as Saker's own spreadsheets."""
    from openpyxl import load_workbook

    from app.services import live_files

    book = load_workbook(path, data_only=False, read_only=True)
    cached = load_workbook(path, data_only=True, read_only=True)
    sheets = []
    for ws in book.worksheets[:12]:
        rows = []
        for row in ws.iter_rows(max_row=MAX_ROWS + 1, max_col=MAX_COLS):
            rows.append(["" if c.value is None else str(c.value) for c in row])
        while rows and not any(rows[-1]):
            rows.pop()
        sheets.append({"name": ws.title, "cells": rows})
    try:
        values = live_files.computed(json.dumps({"sheets": sheets}))
    except Exception:  # noqa: BLE001 - a formula we don't know: show what Excel saved instead
        values = None
    parts = []
    for n, sheet in enumerate(sheets):
        if values is not None:
            rows = values[sheet["name"]]
        else:
            ws = cached.worksheets[n]
            rows = [["" if c.value is None else str(c.value) for c in row]
                    for row in ws.iter_rows(max_row=len(sheet["cells"]), max_col=MAX_COLS)]
        if len(sheets) > 1:
            parts.append(f"<h2 class='tab'>{html.escape(sheet['name'])}</h2>")
        parts.append(_grid([[_tidy(v) for v in r] for r in rows]))
    return "".join(parts)


def _tidy(value: str) -> str:
    try:
        number = float(value)
    except ValueError:
        return value
    if number == int(number) and abs(number) < 1e15:
        return f"{int(number):,}"
    return f"{number:,.2f}"


def _csv(path: Path, delimiter: str) -> str:
    rows = list(csv.reader(io.StringIO(_read(path)), delimiter=delimiter))
    return _grid(rows)


def _docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    out = ["<div class='doc'>"]
    in_list = False
    body = doc.element.body
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = html.escape(para.text)
            style = (para.style.name if para.style is not None else "").lower()
            bullet = "list" in style
            if bullet and not in_list:
                out.append("<ul>")
                in_list = True
            elif not bullet and in_list:
                out.append("</ul>")
                in_list = False
            if not text.strip():
                continue
            if style.startswith("title"):
                out.append(f"<h1>{text}</h1>")
            elif style.startswith("heading"):
                level = next((c for c in style if c.isdigit()), "2")
                out.append(f"<h{min(int(level) + 1, 4)}>{text}</h{min(int(level) + 1, 4)}>")
            elif bullet:
                out.append(f"<li>{text}</li>")
            else:
                runs = "".join(f"<b>{html.escape(r.text)}</b>" if r.bold else html.escape(r.text) for r in para.runs)
                out.append(f"<p>{runs or text}</p>")
        elif tag == "tbl":
            if in_list:
                out.append("</ul>")
                in_list = False
            table = Table(child, doc)
            rows = "".join("<tr>" + "".join(f"<td>{html.escape(c.text)}</td>" for c in r.cells) + "</tr>" for r in table.rows[:200])
            out.append(f"<table>{rows}</table>")
    if in_list:
        out.append("</ul>")
    out.append("</div>")
    return "".join(out)


def _pptx(path: Path) -> str:
    from pptx import Presentation
    from pptx.util import Emu

    deck = Presentation(str(path))
    width, height = deck.slide_width or Emu(12192000), deck.slide_height or Emu(6858000)
    out = ["<div class='slides'>"]
    for number, slide in enumerate(deck.slides, 1):
        background = ""
        try:
            fill = slide.background.fill
            if fill.type == 1:  # solid
                background = f"background:#{fill.fore_color.rgb};"
        except Exception:  # noqa: BLE001
            pass
        dark = background and _is_dark(background[-7:-1])
        parts = [f"<section class='slide' style='{background}{'color:#f2f0ea;' if dark else ''}'>"]
        for shape in slide.shapes:
            if shape.left is None or shape.width is None:
                continue
            box = (f"left:{shape.left / width * 100:.2f}%;top:{shape.top / height * 100:.2f}%;"
                   f"width:{shape.width / width * 100:.2f}%;height:{shape.height / height * 100:.2f}%;")
            if shape.shape_type == 13:  # picture
                try:
                    image = shape.image
                    if len(image.blob) < 3_000_000:
                        data = base64.b64encode(image.blob).decode()
                        parts.append(f"<div class='s' style='{box}'><img src='data:{image.content_type};base64,{data}' alt=''></div>")
                except Exception:  # noqa: BLE001
                    pass
            elif getattr(shape, "has_chart", False) and shape.has_chart:
                parts.append(f"<div class='s' style='{box}'>{_chart(shape.chart, bool(dark))}</div>")
            elif getattr(shape, "has_table", False) and shape.has_table:
                rows = "".join("<tr>" + "".join(f"<td>{html.escape(c.text)}</td>" for c in r.cells) + "</tr>"
                               for r in shape.table.rows)
                parts.append(f"<div class='s' style='{box}'><table style='width:100%;font-size:1.3cqw'>{rows}</table></div>")
            elif shape.has_text_frame and shape.text_frame.text.strip():
                size, bold, color = _font(shape)
                style = f"{box}font-size:{size:.2f}cqw;{'font-weight:700;' if bold else ''}{f'color:#{color};' if color else ''}"
                parts.append(f"<div class='s' style='{style}'>{html.escape(shape.text_frame.text)}</div>")
        parts.append(f"<span class='num'>{number}</span></section>")
        out.append("".join(parts))
    out.append("</div>")
    if len(out) == 2:
        return "<p class='more'>This deck has no slides.</p>"
    return "".join(out)


def _chart(chart, dark: bool) -> str:
    """A chart in the deck, drawn with the same chart code as Saker's own slides."""
    import csv as _csv

    from app.services import slide_parts

    try:
        plot = chart.plots[0]
        labels = [str(c) for c in plot.categories]
        series = [(s.name or f"Series {n + 1}", list(s.values)) for n, s in enumerate(plot.series)]
        kind = "pie" if "PIE" in str(chart.chart_type) or "DOUGHNUT" in str(chart.chart_type) else \
            "line" if "LINE" in str(chart.chart_type) else "bar"
    except Exception:  # noqa: BLE001
        return "<div class='chart' style='height:100%'>Chart</div>"
    out = io.StringIO()
    writer = _csv.writer(out)
    writer.writerow(["", *[name for name, _ in series]])
    for n, label in enumerate(labels):
        writer.writerow([label, *[values[n] if n < len(values) and values[n] is not None else 0 for _, values in series]])
    svg = slide_parts.chart_svg({"type": kind, "data": out.getvalue()}, dark)
    return svg.replace("<svg ", "<svg style='width:100%;height:100%' ", 1) if svg else ""


def _font(shape) -> tuple[float, bool, str]:
    """Size (as % of slide width, so text scales with the preview), bold, colour of the first run."""
    for para in shape.text_frame.paragraphs:
        for run in para.runs:
            size = run.font.size or para.font.size
            points = size.pt if size else 18
            color = ""
            for font in (run.font, para.font):
                try:
                    if font.color and font.color.type is not None and font.color.rgb is not None:
                        color = str(font.color.rgb)
                        break
                except Exception:  # noqa: BLE001 - theme colours have no plain RGB
                    continue
            return points / 9.6, bool(run.font.bold or para.font.bold), color
    return 1.9, False, ""


def _is_dark(hex_color: str) -> bool:
    try:
        r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return False
    return (r * 299 + g * 587 + b * 114) / 1000 < 128
