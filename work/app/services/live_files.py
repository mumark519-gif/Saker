"""Spreadsheets, slide decks and whiteboards you edit yourself, like Claude's Sheets, Slides and Whiteboard.

They are editable artifacts (same versions, share links and Artifacts list as documents) whose content is JSON:

- sheet:  {"sheets": [{"name": "Sheet1", "cells": [["Item", "Price"], ["Tea", "3"], ["Total", "=SUM(B2:B2)"]],
           "widths": {"0": 160}}]}
  Cells are text. One that starts with "=" is a formula: + - * / ^ & and comparisons, A1 refs, A1:B9 ranges,
  Sheet2!A1, and SUM AVERAGE MIN MAX COUNT COUNTA ROUND ABS IF AND OR NOT CONCAT LEN UPPER LOWER.
  The editor computes live in the browser (src/work/sheetFormula.ts); this module computes the same values for
  exports, the share page and Saker itself. Both are tested against tests/fixtures/sheet_formulas.json.
- slides: {"theme": "dark" | "light", "slides": [{"layout": "title" | "content" | "two" | "quote" | "image" | "chart"
           | "stats" | "section", "title": "...", "body": "markdown", "right": "markdown (two)", "notes": "...",
           "image": "https://... or data:image/...", "chart": {"type": "bar|line|pie", "data": "CSV"}}]}
           (pictures, charts, big numbers and tables: see slide_parts.py)
- board:  {"items": [{"id": "n1", "type": "note" | "box" | "text" | "arrow", "x": 0, "y": 0, "w": 180, "h": 120,
           "text": "...", "color": "yellow", "from": "n1", "to": "n2"}]}
"""
from __future__ import annotations

import csv
import html
import io
import json
import math
import re
from typing import Any

from fastapi import HTTPException

KINDS = {"sheet", "slides", "board", "motion"}  # motion lives in motion.py
MAX_ROWS, MAX_COLS, MAX_SHEETS = 2000, 60, 12
MAX_SLIDES, MAX_ITEMS = 80, 400
COLORS = {"yellow": "#f4d35e", "green": "#7bd389", "blue": "#7cb4f2", "pink": "#f2a7c3", "purple": "#b9a3f2",
          "orange": "#f5a65b", "gray": "#c9c7c0", "white": "#fafaf7"}


# ----------------------------------------------------------------------------- validation

def _bad(message: str) -> HTTPException:
    return HTTPException(422, message)


def normalize(kind: str, content: str) -> str:
    """Check and tidy a sheet / slides / board. Returns compact JSON. Raises 422 with a plain reason."""
    if kind == "motion":
        from app.services import motion

        return motion.normalize(content)
    try:
        data = json.loads(content) if content.strip() else {}
    except json.JSONDecodeError as exc:
        raise _bad(f"The {kind} isn't valid JSON: {exc.msg} (line {exc.lineno}).") from exc
    if not isinstance(data, dict):
        raise _bad(f"The {kind} must be a JSON object.")
    if kind == "sheet":
        sheets = data.get("sheets") or [{"name": "Sheet1", "cells": [[""]]}]
        if not isinstance(sheets, list) or not sheets:
            raise _bad("A spreadsheet needs a list of sheets.")
        out = []
        for n, sheet in enumerate(sheets[:MAX_SHEETS]):
            cells = sheet.get("cells") if isinstance(sheet, dict) else None
            if not isinstance(cells, list):
                raise _bad(f"Sheet {n + 1} needs cells: a list of rows.")
            rows = []
            for row in cells[:MAX_ROWS]:
                row = row if isinstance(row, list) else [row]
                rows.append(["" if v is None else (str(v) if not isinstance(v, bool) else ("TRUE" if v else "FALSE"))
                             for v in row[:MAX_COLS]])
            name = re.sub(r"[!'\[\]]", "", str(sheet.get("name") or f"Sheet{n + 1}"))[:40] or f"Sheet{n + 1}"
            entry: dict[str, Any] = {"name": name, "cells": rows or [[""]]}
            widths = sheet.get("widths")
            if isinstance(widths, dict):
                entry["widths"] = {str(k): max(40, min(int(v), 600)) for k, v in list(widths.items())[:MAX_COLS]
                                   if str(k).isdigit() and isinstance(v, (int, float))}
            out.append(entry)
        return json.dumps({"sheets": out}, ensure_ascii=False, separators=(",", ":"))
    if kind == "slides":
        slides = data.get("slides")
        if not isinstance(slides, list) or not slides:
            raise _bad("A deck needs a list of slides.")
        clean = []
        for slide in slides[:MAX_SLIDES]:
            slide = slide if isinstance(slide, dict) else {"body": str(slide)}
            from app.services import slide_parts

            layout = slide.get("layout") if slide.get("layout") in slide_parts.LAYOUTS else "content"
            tidy = {"layout": layout, **{k: str(slide.get(k) or "")[:8000] for k in ("title", "body", "right", "notes")}}
            image, chart = slide_parts.clean_image(slide.get("image")), slide_parts.clean_chart(slide.get("chart"))
            if image:
                tidy["image"] = image
            if chart:
                tidy["chart"] = chart
            if layout == "chart" and not chart:
                tidy["layout"] = "content"
            if layout == "image" and not image:
                tidy["layout"] = "title"
            clean.append(tidy)
        theme = data.get("theme") if data.get("theme") in {"dark", "light"} else "dark"
        return json.dumps({"theme": theme, "slides": clean}, ensure_ascii=False, separators=(",", ":"))
    if kind == "board":
        items = data.get("items") or []
        if not isinstance(items, list):
            raise _bad("A whiteboard needs a list of items.")
        clean, ids = [], set()
        for n, item in enumerate(items[:MAX_ITEMS]):
            if not isinstance(item, dict):
                continue
            kind_ = item.get("type") if item.get("type") in {"note", "box", "text", "arrow"} else "note"
            ident = str(item.get("id") or f"i{n + 1}")[:40]
            if ident in ids:
                ident = f"{ident}-{n}"
            ids.add(ident)
            entry = {"id": ident, "type": kind_, "text": str(item.get("text") or "")[:2000]}
            if kind_ == "arrow":
                entry.update({"from": str(item.get("from") or ""), "to": str(item.get("to") or "")})
            else:
                entry.update({k: _num(item.get(k), d) for k, d in (("x", 40 * n), ("y", 40 * n), ("w", 180), ("h", 120))})
                entry["color"] = item.get("color") if item.get("color") in COLORS else ("yellow" if kind_ == "note" else "white")
            clean.append(entry)
        known = {i["id"] for i in clean if i["type"] != "arrow"}
        clean = [i for i in clean if i["type"] != "arrow" or (i["from"] in known and i["to"] in known)]
        return json.dumps({"items": clean}, ensure_ascii=False, separators=(",", ":"))
    raise _bad("Unknown kind.")


def _num(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(default)
    return max(-20000.0, min(20000.0, round(number, 1))) if math.isfinite(number) else float(default)


def starter(kind: str) -> str:
    if kind == "motion":
        from app.services import motion

        return motion.starter()
    if kind == "sheet":
        return json.dumps({"sheets": [{"name": "Sheet1", "cells": [["", "", ""], ["", "", ""], ["", "", ""]]}]})
    if kind == "slides":
        return json.dumps({"theme": "dark", "slides": [{"layout": "title", "title": "Untitled deck", "body": "", "right": "", "notes": ""}]})
    return json.dumps({"items": []})


# ----------------------------------------------------------------------------- formulas

class FormulaError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


TOKEN = re.compile(r"""\s*(?:
    (?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?) |
    (?P<str>"(?:[^"]|"")*") |
    (?P<ref>(?:(?P<sheet>[A-Za-z0-9_]+)!)?\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?) |
    (?P<name>[A-Za-z_][A-Za-z0-9_.]*) |
    (?P<op><>|<=|>=|[-+*/^&=<>(),:%])
)""", re.VERBOSE)


def col_index(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def col_name(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        name = chr(65 + rem) + name
    return name


def _tokens(text: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise FormulaError("#ERROR!")
        kind = m.lastgroup if m.lastgroup != "sheet" else "ref"
        for group in ("num", "str", "ref", "name", "op"):
            if m.group(group) is not None:
                kind = group
                break
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out


class Book:
    """Values of every sheet, computed on demand with cycle detection."""

    def __init__(self, sheets: list[dict]):
        self.sheets = {s["name"].lower(): s["cells"] for s in sheets}
        self.order = [s["name"].lower() for s in sheets]
        self.cache: dict[tuple[str, int, int], Any] = {}
        self.busy: set[tuple[str, int, int]] = set()

    def raw(self, sheet: str, row: int, col: int) -> str:
        cells = self.sheets.get(sheet)
        if cells is None:
            raise FormulaError("#REF!")
        if row < len(cells) and col < len(cells[row]):
            return cells[row][col]
        return ""

    def value(self, sheet: str, row: int, col: int) -> Any:
        key = (sheet, row, col)
        if key in self.cache:
            return self.cache[key]
        if key in self.busy:
            raise FormulaError("#CYCLE!")
        text = self.raw(sheet, row, col)
        self.busy.add(key)
        try:
            result = self._compute(sheet, text)
        except FormulaError as exc:
            result = exc.code
        except (ZeroDivisionError, OverflowError):
            result = "#DIV/0!"
        except RecursionError:
            result = "#CYCLE!"
        finally:
            self.busy.discard(key)
        self.cache[key] = result
        return result

    def _compute(self, sheet: str, text: str) -> Any:
        if not text.startswith("="):
            return literal(text)
        parser = _Parser(self, sheet, _tokens(text[1:]))
        result = parser.expr()
        if parser.pos != len(parser.toks):
            raise FormulaError("#ERROR!")
        if isinstance(result, list):
            result = result[0][0] if result and result[0] else ""
        if isinstance(result, str) and result.startswith("#") and result.endswith(("!", "?", "A")):
            raise FormulaError(result)
        return result

    def grid(self, name: str) -> list[list[Any]]:
        sheet = name.lower()
        cells = self.sheets[sheet]
        return [[self.value(sheet, r, c) for c in range(len(row))] for r, row in enumerate(cells)]


def literal(text: str) -> Any:
    stripped = text.strip()
    if stripped == "":
        return ""
    if stripped.upper() in {"TRUE", "FALSE"}:
        return stripped.upper() == "TRUE"
    plain = stripped.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", stripped) else stripped
    try:
        number = float(plain)
    except ValueError:
        return text
    return int(number) if number.is_integer() and "." not in plain and "e" not in plain.lower() else number


ERRORS = ("#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#ERROR!", "#CYCLE!", "#N/A")


def _is_error(v: Any) -> bool:
    return isinstance(v, str) and v in ERRORS


def to_number(v: Any) -> float:
    if _is_error(v):
        raise FormulaError(v)
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if v == "":
        return 0.0
    lit = literal(str(v))
    if isinstance(lit, (int, float)) and not isinstance(lit, bool):
        return float(lit)
    raise FormulaError("#VALUE!")


def to_text(v: Any) -> str:
    if _is_error(v):
        raise FormulaError(v)
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return fmt(v)
    return str(v)


def fmt(v: Any) -> str:
    """How a value shows in a cell (the browser editor formats the same way)."""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{round(v, 10):.10g}"
    return str(v)


def _flat(args: list[Any]) -> list[Any]:
    out = []
    for a in args:
        if isinstance(a, list):
            for row in a:
                out.extend(row)
        else:
            out.append(a)
    return out


def _numbers(args: list[Any], strict_scalars: bool = True) -> list[float]:
    nums = []
    for a in args:
        if isinstance(a, list):  # ranges: only real numbers count, like spreadsheets
            for row in a:
                for v in row:
                    if _is_error(v):
                        raise FormulaError(v)
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        nums.append(float(v))
        else:
            nums.append(to_number(a))
    return nums


def _round(x: float, digits: int) -> float:
    q = 10 ** digits
    return math.floor(abs(x) * q + 0.5) / q * (1 if x >= 0 else -1)


FUNCTIONS = {
    "SUM": lambda a: sum(_numbers(a)),
    "AVERAGE": lambda a: (lambda n: sum(n) / len(n) if n else (_ for _ in ()).throw(FormulaError("#DIV/0!")))(_numbers(a)),
    "MIN": lambda a: min(_numbers(a), default=0.0),
    "MAX": lambda a: max(_numbers(a), default=0.0),
    "COUNT": lambda a: float(sum(1 for v in _flat(a) if isinstance(v, (int, float)) and not isinstance(v, bool))),
    "COUNTA": lambda a: float(sum(1 for v in _flat(a) if v != "")),
    "ROUND": lambda a: _round(to_number(a[0]), int(to_number(a[1])) if len(a) > 1 else 0),
    "ABS": lambda a: abs(to_number(a[0])),
    "AND": lambda a: all(bool(to_number(v)) if not isinstance(v, bool) else v for v in _flat(a)),
    "OR": lambda a: any(bool(to_number(v)) if not isinstance(v, bool) else v for v in _flat(a)),
    "NOT": lambda a: not (a[0] if isinstance(a[0], bool) else bool(to_number(a[0]))),
    "CONCAT": lambda a: "".join(to_text(v) for v in _flat(a)),
    "LEN": lambda a: float(len(to_text(a[0]))),
    "UPPER": lambda a: to_text(a[0]).upper(),
    "LOWER": lambda a: to_text(a[0]).lower(),
}


class _Parser:
    """expr := comparison; comparison := concat (op concat)*; concat := add (& add)*; add := mul ((+|-) mul)*;
    mul := power ((*|/) power)*; power := unary (^ unary)*; unary := (-|+) unary | postfix; postfix := atom %?"""

    def __init__(self, book: Book, sheet: str, toks: list[tuple[str, str]]):
        self.book, self.sheet, self.toks, self.pos = book, sheet, toks, 0

    def peek(self) -> tuple[str, str] | None:
        return self.toks[self.pos] if self.pos < len(self.toks) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None or (value is not None and tok[1] != value):
            raise FormulaError("#ERROR!")
        self.pos += 1
        return tok

    def expr(self) -> Any:
        left = self.concat()
        while (tok := self.peek()) and tok[0] == "op" and tok[1] in {"=", "<>", "<", ">", "<=", ">="}:
            self.take()
            right = self.concat()
            left = _compare(tok[1], self._scalar(left), self._scalar(right))
        return left

    def concat(self) -> Any:
        left = self.add()
        while (tok := self.peek()) and tok == ("op", "&"):
            self.take()
            left = to_text(self._scalar(left)) + to_text(self._scalar(self.add()))
        return left

    def add(self) -> Any:
        left = self.mul()
        while (tok := self.peek()) and tok[0] == "op" and tok[1] in {"+", "-"}:
            self.take()
            a, b = to_number(self._scalar(left)), to_number(self._scalar(self.mul()))
            left = a + b if tok[1] == "+" else a - b
        return left

    def mul(self) -> Any:
        left = self.power()
        while (tok := self.peek()) and tok[0] == "op" and tok[1] in {"*", "/"}:
            self.take()
            a, b = to_number(self._scalar(left)), to_number(self._scalar(self.power()))
            if tok[1] == "/" and b == 0:
                raise FormulaError("#DIV/0!")
            left = a * b if tok[1] == "*" else a / b
        return left

    def power(self) -> Any:
        left = self.unary()
        while (tok := self.peek()) and tok == ("op", "^"):
            self.take()
            left = to_number(self._scalar(left)) ** to_number(self._scalar(self.unary()))
        return left

    def unary(self) -> Any:
        tok = self.peek()
        if tok and tok[0] == "op" and tok[1] in {"-", "+"}:
            self.take()
            value = to_number(self._scalar(self.unary()))
            return -value if tok[1] == "-" else value
        value = self.atom()
        if self.peek() == ("op", "%"):
            self.take()
            value = to_number(self._scalar(value)) / 100
        return value

    def atom(self) -> Any:
        tok = self.take()
        kind, text = tok
        if kind == "num":
            return float(text)
        if kind == "str":
            return text[1:-1].replace('""', '"')
        if kind == "ref":
            return self._ref(text)
        if kind == "name":
            upper = text.upper()
            if upper in {"TRUE", "FALSE"} and self.peek() != ("op", "("):
                return upper == "TRUE"
            self.take("(")
            if upper == "IF":
                return self._if()
            args = []
            if self.peek() != ("op", ")"):
                args.append(self.expr())
                while self.peek() == ("op", ","):
                    self.take()
                    args.append(self.expr())
            self.take(")")
            fn = FUNCTIONS.get(upper)
            if fn is None:
                raise FormulaError("#NAME?")
            if not args and upper not in {"SUM", "COUNT", "COUNTA", "CONCAT", "MIN", "MAX", "AND", "OR"}:
                raise FormulaError("#VALUE!")
            result = fn(args)
            return float(result) if isinstance(result, int) and not isinstance(result, bool) else result
        if tok == ("op", "("):
            value = self.expr()
            self.take(")")
            return value
        raise FormulaError("#ERROR!")

    def _if(self) -> Any:
        cond = self.expr()
        then, otherwise = False, False
        if self.peek() == ("op", ","):
            self.take()
            then = self.expr()
            if self.peek() == ("op", ","):
                self.take()
                otherwise = self.expr()
        self.take(")")
        c = self._scalar(cond)
        truthy = c if isinstance(c, bool) else bool(to_number(c))
        return then if truthy else otherwise

    def _ref(self, text: str) -> Any:
        sheet = self.sheet
        if "!" in text:
            name, text = text.split("!", 1)
            sheet = name.lower()
            if sheet not in self.book.sheets:
                raise FormulaError("#REF!")
        text = text.replace("$", "")
        if ":" in text:
            a, b = text.split(":")
            (r1, c1), (r2, c2) = _cell(a), _cell(b)
            r1, r2, c1, c2 = min(r1, r2), max(r1, r2), min(c1, c2), max(c1, c2)
            if (r2 - r1 + 1) * (c2 - c1 + 1) > 100_000:
                raise FormulaError("#REF!")
            return [[self.book.value(sheet, r, c) for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)]
        r, c = _cell(text)
        return self.book.value(sheet, r, c)

    @staticmethod
    def _scalar(v: Any) -> Any:
        if isinstance(v, list):
            raise FormulaError("#VALUE!")
        if _is_error(v):
            raise FormulaError(v)
        return v


def _cell(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"([A-Za-z]{1,3})(\d+)", text)
    if not m or int(m.group(2)) < 1:
        raise FormulaError("#REF!")
    return int(m.group(2)) - 1, col_index(m.group(1))


def _compare(op: str, a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        a, b = a.lower(), b.lower()
    elif isinstance(a, str) or isinstance(b, str):
        if op == "=":
            return False
        if op == "<>":
            return True
        a, b = to_text(a).lower(), to_text(b).lower()
    else:
        a, b = to_number(a), to_number(b)
    return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def computed(content: str) -> dict[str, list[list[str]]]:
    """Every sheet's shown values: {sheet name: rows of display text}."""
    data = json.loads(content)
    book = Book(data["sheets"])
    return {s["name"]: [[fmt(v) for v in row] for row in book.grid(s["name"])] for s in data["sheets"]}


# ----------------------------------------------------------------------------- reading it as text (for Saker)

def as_text(kind: str, content: str, limit: int = 30_000) -> str:
    """What Saker reads when it opens the file: formulas and their values for sheets, the outline for decks."""
    if kind == "motion":
        from app.services import motion

        return motion.as_text(content, limit)
    data = json.loads(content)
    if kind == "sheet":
        values = computed(content)
        parts = []
        for sheet in data["sheets"]:
            shown = values[sheet["name"]]
            lines = [f"## Sheet {sheet['name']}"]
            for r, row in enumerate(sheet["cells"]):
                cells = [f"{col_name(c)}{r + 1}={raw}" + (f" → {shown[r][c]}" if raw.startswith("=") else "")
                         for c, raw in enumerate(row) if raw != ""]
                if cells:
                    lines.append(" | ".join(cells))
            parts.append("\n".join(lines))
        return "\n\n".join(parts)[:limit]
    if kind == "slides":
        def picture(src: str) -> str:
            return "a picture Saker embedded" if src.startswith("data:") else src

        return "\n\n".join(f"## Slide {n + 1} ({s['layout']}): {s['title']}\n{s['body']}"
                           + (f"\n[right column]\n{s['right']}" if s.get("right") else "")
                           + (f"\n[image] {picture(s['image'])}" if s.get("image") else "")
                           + (f"\n[chart: {s['chart']['type']}]\n{s['chart']['data']}" if s.get("chart") else "")
                           + (f"\n[notes] {s['notes']}" if s.get("notes") else "")
                           for n, s in enumerate(data["slides"]))[:limit]
    return json.dumps(data, ensure_ascii=False, indent=1)[:limit]


# ----------------------------------------------------------------------------- exports

def export_xlsx(content: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    data = json.loads(content)
    book = Workbook()
    book.remove(book.active)
    for sheet in data["sheets"]:
        ws = book.create_sheet(sheet["name"][:31])
        for r, row in enumerate(sheet["cells"]):
            for c, raw in enumerate(row):
                if raw == "":
                    continue
                cell = ws.cell(row=r + 1, column=c + 1)
                if raw.startswith("="):
                    cell.value = raw  # a real formula in Excel
                else:
                    lit = literal(raw)
                    cell.value = lit
                if r == 0:
                    cell.font = Font(bold=True)
        for col, width in (sheet.get("widths") or {}).items():
            ws.column_dimensions[col_name(int(col))].width = max(6, width / 7)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def export_csv(content: str, sheet_index: int = 0) -> str:
    data = json.loads(content)
    name = data["sheets"][min(sheet_index, len(data["sheets"]) - 1)]["name"]
    out = io.StringIO()
    csv.writer(out).writerows(computed(content)[name])
    return out.getvalue()


def _plain(markdown_text: str) -> list[str]:
    lines = []
    for line in markdown_text.splitlines():
        line = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", line)
        line = re.sub(r"[*_`#>]", "", line).strip()
        if line:
            lines.append(line)
    return lines


def export_pptx(content: str, title: str) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    data = json.loads(content)
    dark = data.get("theme") == "dark"
    bg, fg, accent = (RGBColor(0x26, 0x26, 0x24), RGBColor(0xF2, 0xF0, 0xEA), RGBColor(0x20, 0xB4, 0x86)) if dark else \
        (RGBColor(0xFA, 0xF9, 0xF5), RGBColor(0x1F, 0x1E, 0x1D), RGBColor(0x16, 0xA0, 0x74))
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    blank = deck.slide_layouts[6]

    def box(slide, x, y, w, h, lines, size, bold=False, color=fg):
        frame = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        frame.word_wrap = True
        for n, text in enumerate(lines or [""]):
            para = frame.paragraphs[0] if n == 0 else frame.add_paragraph()
            para.text = text
            para.font.size, para.font.bold, para.font.color.rgb = Pt(size), bold, color
            para.space_after = Pt(size * 0.5)

    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION

    from app.services import slide_parts

    muted = RGBColor(0xB9, 0xB6, 0xAE) if dark else RGBColor(0x6B, 0x69, 0x63)

    def picture(slide, src, x, y, w, h, cover=True):
        data = slide_parts.image_bytes(src)
        if not data:
            return False
        try:
            from PIL import Image

            with Image.open(io.BytesIO(data)) as img:
                iw, ih = img.size
        except Exception:  # noqa: BLE001
            return False
        shape = slide.shapes.add_picture(io.BytesIO(data), Inches(x), Inches(y), Inches(w), Inches(h))
        box_ratio, img_ratio = w / h, iw / ih
        if cover and abs(box_ratio - img_ratio) > 0.01:  # crop to fill, like the slide on screen
            if img_ratio > box_ratio:
                cut = (1 - box_ratio / img_ratio) / 2
                shape.crop_left = shape.crop_right = cut
            else:
                cut = (1 - img_ratio / box_ratio) / 2
                shape.crop_top = shape.crop_bottom = cut
        return True

    def body(slide, text, x, y, w, h, size=22):
        size = max(11, round(size * shrink))
        rows = slide_parts.table(text)
        rest = slide_parts.without_table(text) if rows else text
        if rest:
            box(slide, x, y, w, h if not rows else min(h, 1.2), _plain(rest), size)
        if rows:
            top = y + (1.3 if rest else 0)
            shape = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(top), Inches(w),
                                           Inches(min(h - (top - y), 0.45 * len(rows))))
            for r, row in enumerate(rows):
                for c, value in enumerate(row):
                    cell = shape.table.cell(r, c)
                    cell.text = re.sub(r"\*\*(.+?)\*\*", r"\1", value)
                    para = cell.text_frame.paragraphs[0]
                    para.font.size, para.font.bold = Pt(14), r == 0
                    para.font.color.rgb = fg
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = (RGBColor(0x30, 0x30, 0x2E) if dark else RGBColor(0xF0, 0xEE, 0xE8)) if r == 0 \
                        else bg

    def chart(slide, spec_chart, x, y, w, h):
        labels, series = slide_parts.parse_chart(spec_chart)
        if not labels:
            return
        data = CategoryChartData()
        data.categories = labels
        for name, values in (series[:1] if spec_chart["type"] == "pie" else series):
            data.add_series(name, values)
        kind = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS, "pie": XL_CHART_TYPE.PIE}[spec_chart["type"]]
        graphic = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data).chart
        graphic.font.size, graphic.font.color.rgb = Pt(13), fg
        graphic.has_legend = spec_chart["type"] == "pie" or len(series) > 1
        if graphic.has_legend:
            graphic.legend.position, graphic.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
            graphic.legend.font.color.rgb = fg
        plot = graphic.plots[0]
        if spec_chart["type"] == "pie":
            for n, point in enumerate(plot.series[0].points):
                point.format.fill.solid()
                point.format.fill.fore_color.rgb = RGBColor.from_string(slide_parts.PALETTE[n % 6][1:])
        else:
            for n, line in enumerate(plot.series):
                color = RGBColor.from_string(slide_parts.PALETTE[n % 6][1:])
                if spec_chart["type"] == "bar":
                    line.format.fill.solid()
                    line.format.fill.fore_color.rgb = color
                else:
                    line.format.line.color.rgb = color
                    line.format.line.width = Pt(3)
            for axis in (graphic.category_axis, graphic.value_axis):
                axis.tick_labels.font.color.rgb = muted
                axis.format.line.color.rgb = muted
            graphic.value_axis.has_major_gridlines = True
            graphic.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0x3A, 0x39, 0x36) if dark else RGBColor(0xE3, 0xE1, 0xDA)

    for spec in data["slides"]:
        shrink = slide_parts.density(spec)
        slide = deck.slides.add_slide(blank)
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = bg
        layout = spec["layout"]
        image = spec.get("image") or ""
        if layout == "image" and image:
            picture(slide, image, 0, 0, 13.333, 7.5)
            band = slide.shapes.add_shape(1, Inches(0), Inches(5.0), Inches(13.333), Inches(2.5))
            band.fill.solid()
            band.fill.fore_color.rgb = RGBColor(0, 0, 0)
            band.fill.transparency = 0.35  # not every viewer honours this; the text stays readable either way
            band.line.fill.background()
            box(slide, 0.8, 5.25, 11.7, 1.0, [spec["title"]], 36, True, RGBColor(0xFF, 0xFF, 0xFF))
            box(slide, 0.8, 6.25, 11.7, 1.0, _plain(spec["body"]), 18, color=RGBColor(0xEE, 0xEE, 0xEE))
        elif layout in {"title", "section"}:
            text_w = 6.4 if image else 11.5
            box(slide, 0.9, 2.4, text_w, 1.6, [spec["title"]], 48 if layout == "title" else 44, True,
                accent if layout == "section" else fg)
            box(slide, 0.9, 4.1, text_w, 2, _plain(spec["body"]), 22, color=accent if layout == "title" else muted)
            if image:
                picture(slide, image, 7.6, 0.9, 5.0, 5.7)
        elif layout == "quote":
            box(slide, 1.4, 2.0, 10.5, 3, _plain(spec["body"]) or [spec["title"]], 34, True)
            if spec["title"] and spec["body"]:
                box(slide, 1.4, 5.3, 10.5, 1, [spec["title"]], 18, color=accent)
        elif layout == "stats":
            box(slide, 0.8, 0.5, 11.7, 1.1, [spec["title"]], 34, True)
            items = slide_parts.stats(spec["body"])
            width = 11.7 / max(1, len(items))
            for n, (value, label) in enumerate(items):
                box(slide, 0.8 + n * width, 2.6, width - 0.3, 1.4, [value], 54, True, accent)
                box(slide, 0.8 + n * width, 4.0, width - 0.3, 1.5, [label], 18, color=muted)
        elif layout == "chart" and spec.get("chart"):
            box(slide, 0.8, 0.5, 11.7, 1.1, [spec["title"]], 34, True)
            if spec["body"].strip():
                body(slide, spec["body"], 0.8, 1.8, 4.2, 5.2, 18)
                chart(slide, spec["chart"], 5.3, 1.7, 7.4, 5.4)
            else:
                chart(slide, spec["chart"], 0.8, 1.7, 11.7, 5.4)
        else:
            box(slide, 0.8, 0.5, 11.7, 1.1, [spec["title"]], 34, True)
            if layout == "two":
                body(slide, spec["body"], 0.8, 1.8, 5.6, 5, 20)
                body(slide, spec["right"], 6.9, 1.8, 5.6, 5, 20)
            elif image:
                body(slide, spec["body"], 0.8, 1.8, 6.0, 5.2, 20)
                picture(slide, image, 7.2, 1.8, 5.3, 5.0)
            else:
                body(slide, spec["body"], 0.8, 1.8, 11.7, 5.2, 22)
        if spec.get("notes"):
            slide.notes_slide.notes_text_frame.text = spec["notes"]
    deck.core_properties.title = title[:200]
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


def board_svg(content: str) -> str:
    items = json.loads(content)["items"]
    shapes = [i for i in items if i["type"] != "arrow"]
    if not shapes:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200"><text x="20" y="40">Empty board</text></svg>'
    x0 = min(i["x"] for i in shapes) - 40
    y0 = min(i["y"] for i in shapes) - 40
    x1 = max(i["x"] + i["w"] for i in shapes) + 40
    y1 = max(i["y"] + i["h"] for i in shapes) + 40
    by_id = {i["id"]: i for i in shapes}
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {x1 - x0} {y1 - y0}" '
             f'width="{x1 - x0}" height="{y1 - y0}" font-family="system-ui, sans-serif">',
             '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
             '<path d="M0,0 L10,5 L0,10 z" fill="#8a8780"/></marker></defs>',
             f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="#fbfaf7"/>']
    for a in (i for i in items if i["type"] == "arrow"):
        s, e = by_id[a["from"]], by_id[a["to"]]
        (sx, sy), (ex, ey) = edge_points(s, e)
        parts.append(f'<line x1="{sx}" y1="{sy}" x2="{ex}" y2="{ey}" stroke="#8a8780" stroke-width="2" marker-end="url(#a)"/>')
        if a.get("text"):
            parts.append(f'<text x="{(sx + ex) / 2}" y="{(sy + ey) / 2 - 6}" font-size="13" text-anchor="middle" fill="#55534e">{html.escape(a["text"])}</text>')
    for i in shapes:
        if i["type"] != "text":
            radius = 4 if i["type"] == "note" else 10
            parts.append(f'<rect x="{i["x"]}" y="{i["y"]}" width="{i["w"]}" height="{i["h"]}" rx="{radius}" '
                         f'fill="{COLORS[i["color"]]}" stroke="#00000022"/>')
        size = 22 if i["type"] == "text" else 15
        lines = wrap(i["text"], max(4, int(i["w"] / (size * 0.55))))[: max(1, int(i["h"] / (size * 1.3)))]
        top = i["y"] + i["h"] / 2 - (len(lines) - 1) * size * 0.65
        for n, line in enumerate(lines):
            parts.append(f'<text x="{i["x"] + i["w"] / 2}" y="{top + n * size * 1.3 + size * 0.35}" font-size="{size}" '
                         f'text-anchor="middle" fill="#1f1e1d">{html.escape(line)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def edge_points(a: dict, b: dict) -> tuple[tuple[float, float], tuple[float, float]]:
    """Where an arrow leaves box a and enters box b (on their edges, toward each other's centre)."""
    def toward(box: dict, tx: float, ty: float) -> tuple[float, float]:
        cx, cy = box["x"] + box["w"] / 2, box["y"] + box["h"] / 2
        dx, dy = tx - cx, ty - cy
        if dx == 0 and dy == 0:
            return cx, cy
        scale = min(box["w"] / 2 / abs(dx) if dx else math.inf, box["h"] / 2 / abs(dy) if dy else math.inf)
        return round(cx + dx * scale, 1), round(cy + dy * scale, 1)

    ac = (a["x"] + a["w"] / 2, a["y"] + a["h"] / 2)
    bc = (b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
    return toward(a, *bc), toward(b, *ac)


def wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    for para in (text or "").splitlines() or [""]:
        line = ""
        for word in para.split():
            if line and len(line) + 1 + len(word) > width:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        lines.append(line)
    return lines


# ----------------------------------------------------------------------------- the shared page

def page_html(kind: str, content: str, title: str) -> str:
    """A read-only page for a shared sheet, deck or board (served in the sandboxed page host)."""
    if kind == "motion":
        from app.services import motion

        return motion.page_html(content, title)
    import markdown as md

    head = (f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(title)}</title><style>body{{margin:0;font:15px/1.5 system-ui,sans-serif;background:#faf9f5;color:#1f1e1d}}"
            "h1{font-size:20px;margin:20px 24px 8px}table{border-collapse:collapse;margin:0 24px 24px;font-variant-numeric:tabular-nums}"
            "td,th{border:1px solid #e3e1da;padding:5px 9px;min-width:60px;white-space:nowrap}th{background:#f0eee8;color:#6b6963;font-weight:500}"
            "td.n{text-align:right}h2.s{font-size:14px;margin:16px 24px 6px;color:#6b6963}"
            ".deck{display:grid;gap:24px;padding:12px 24px 40px;max-width:1000px;margin:auto}"
            ".slide{aspect-ratio:16/9;border-radius:14px;padding:5% 6%;box-sizing:border-box;overflow:hidden;display:flex;flex-direction:column;gap:12px}"
            ".slide.dark{background:#262624;color:#f2f0ea}.slide.light{background:#fff;color:#1f1e1d;border:1px solid #e3e1da}"
            ".slide h2{margin:0;font-size:clamp(18px,3.2vw,34px)}.slide.title{justify-content:center}.slide.title h2{font-size:clamp(24px,4.6vw,48px)}"
            ".slide .cols{display:grid;grid-template-columns:1fr 1fr;gap:5%}.slide .b{font-size:calc(clamp(12px,1.9vw,20px) * var(--shrink,1))}"
            ".slide.title .b,.slide .acc{color:#20b486}.slide.quote{justify-content:center}.slide.quote .b{font-size:clamp(18px,3vw,32px);font-weight:600}"
            ".slide.section{justify-content:center}.slide.section h2{font-size:clamp(22px,4vw,44px);color:#20b486}"
            ".slide img{max-width:100%;max-height:100%;object-fit:cover;border-radius:10px;display:block}"
            ".slide .pic{display:flex;align-items:center;min-height:0}.slide .pic img{width:100%;height:100%;max-height:60vh}"
            ".slide.image{position:relative;padding:0}.slide.image img{position:absolute;inset:0;width:100%;height:100%;border-radius:0}"
            ".slide.image .cap{position:absolute;left:0;right:0;bottom:0;padding:5% 6%;background:linear-gradient(transparent,rgba(0,0,0,.72));color:#fff}"
            ".slide .stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:4%;margin:auto 0}"
            ".slide .stats b{display:block;font-size:clamp(22px,4.4vw,52px);color:#20b486;line-height:1.1}.slide .stats span{font-size:clamp(11px,1.6vw,17px);opacity:.8}"
            ".slide .chartrow.cols{grid-template-columns:1fr 2fr;align-items:center}.slide .chart{min-height:0;flex:1}.slide .chart svg{width:100%;height:100%}.slide .chartrow{flex:1;min-height:0}"
            ".slide table{margin:4px 0;border-collapse:collapse;font-size:clamp(10px,1.5vw,16px)}.slide table td,.slide table th{border:1px solid rgba(128,128,128,.35);padding:4px 10px;white-space:normal}"
            ".slide.dark table th{background:#30302e;color:#f2f0ea}"
            ".board{padding:16px 24px}.board svg{max-width:100%;height:auto;border-radius:12px;border:1px solid #e3e1da}</style></head><body>"
            f"<h1>{html.escape(title)}</h1>")
    data = json.loads(content)
    if kind == "sheet":
        values = computed(content)
        body = []
        for sheet in data["sheets"]:
            rows = values[sheet["name"]]
            width = max((len(r) for r in rows), default=0)
            if len(data["sheets"]) > 1:
                body.append(f"<h2 class='s'>{html.escape(sheet['name'])}</h2>")
            body.append("<table><tr><th></th>" + "".join(f"<th>{col_name(c)}</th>" for c in range(width)) + "</tr>")
            for r, row in enumerate(rows):
                cells = "".join(f"<td class='{'n' if isinstance(literal(v), (int, float)) and v != '' else ''}'>{html.escape(v)}</td>"
                                for v in row + [""] * (width - len(row)))
                body.append(f"<tr><th>{r + 1}</th>{cells}</tr>")
            body.append("</table>")
        return head + "".join(body) + "</body></html>"
    if kind == "slides":
        theme = data.get("theme", "dark")
        out = ["<div class='deck'>"]
        from app.services import slide_parts

        for s in data["slides"]:
            render = lambda text: md.markdown(html.escape(text), extensions=["sane_lists", "tables"])  # noqa: E731
            img = (f"<img src='{html.escape(s['image'], quote=True)}' alt='' referrerpolicy='no-referrer'>"
                   if s.get("image") else "")
            inner = f"<h2>{html.escape(s['title'])}</h2>"
            layout = s["layout"]
            if layout == "image":
                inner = f"{img}<div class='cap'><h2>{html.escape(s['title'])}</h2><div class='b'>{render(s['body'])}</div></div>"
            elif layout == "stats":
                cells = "".join(f"<div><b>{html.escape(v)}</b><span>{html.escape(lbl)}</span></div>"
                                for v, lbl in slide_parts.stats(s["body"]))
                inner += f"<div class='stats'>{cells}</div>"
            elif layout == "chart" and s.get("chart"):
                chart = slide_parts.chart_svg(s["chart"], theme == "dark")
                text = render(s["body"]) if s["body"].strip() else ""
                inner += f"<div class='{'cols' if text else ''} chartrow'>{f'<div class=b>{text}</div>' if text else ''}<div class='chart'>{chart}</div></div>"
            elif layout == "two":
                inner += f"<div class='cols'><div class='b'>{render(s['body'])}</div><div class='b'>{render(s['right'])}</div></div>"
            elif img and layout in {"content", "title", "section", "quote"}:
                inner += f"<div class='cols'><div class='b'>{render(s['body'])}</div><div class='pic'>{img}</div></div>"
            else:
                inner += f"<div class='b'>{render(s['body'])}</div>"
            shrink = slide_parts.density(s)
            dense = f" style='--shrink:{shrink}'" if shrink < 1 else ""
            out.append(f"<section class='slide {theme} {layout}'{dense}>{inner}</section>")
        return head + "".join(out) + "</div></body></html>"
    return head + f"<div class='board'>{board_svg(content)}</div></body></html>"
