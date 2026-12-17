"""The richer parts of a slide: pictures, charts, big numbers and tables.

A slide can hold, besides its title and Markdown body:
- "image": an https picture, or one embedded as data:image/... (pictures Saker made are embedded so the deck
  works anywhere, including share links and the PowerPoint download);
- "chart": {"type": "bar" | "line" | "pie", "data": "Label,Series 1,Series 2\\n2025,10,8\\n2026,25,15"} (CSV, the
  first row names the series, the first column labels the bars);
- layout "stats": body lines "value | label" shown as big numbers ("PKR 12B | Peshawar grocery market");
- layout "image": a full-bleed picture with the title over it; layout "section": a divider between parts.
Markdown tables in the body show as tables everywhere, PowerPoint included (as a real table).

The browser draws the same things in src/work/SlidesEditor.tsx.
"""
from __future__ import annotations

import base64
import csv
import html
import io
import ipaddress
import math
import re
import socket
from typing import Any
from urllib.parse import urlparse

LAYOUTS = ("title", "content", "two", "quote", "image", "chart", "stats", "section")
CHARTS = ("bar", "line", "pie")
MAX_IMAGE_CHARS = 900_000  # one embedded picture (about 650 KB)
PALETTE = ("#20b486", "#5b8def", "#e8a33d", "#d9677b", "#9b7fe0", "#4fbfbf")
DATA_IMAGE = re.compile(r"^data:image/(png|jpe?g|webp|gif);base64,[A-Za-z0-9+/=]+$")


def clean_image(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("https://") and len(text) <= 2000 and " " not in text:
        return text
    if text.startswith("data:image/") and len(text) <= MAX_IMAGE_CHARS and DATA_IMAGE.match(text):
        return text
    return ""


def clean_chart(value: Any) -> dict | None:
    if not isinstance(value, dict):
        return None
    data = str(value.get("data") or "").strip()[:4000]
    if not data:
        return None
    kind = value.get("type") if value.get("type") in CHARTS else "bar"
    return {"type": kind, "data": data}


def parse_chart(chart: dict) -> tuple[list[str], list[tuple[str, list[float]]]]:
    """(labels, [(series name, values)]) from the chart's CSV. Bad numbers count as 0."""
    rows = [r for r in csv.reader(io.StringIO(chart.get("data", ""))) if any(c.strip() for c in r)]
    if not rows:
        return [], []
    header, body = rows[0], rows[1:13]
    names = [h.strip() or f"Series {n}" for n, h in enumerate(header[1:5], 1)] or ["Value"]

    def number(cell: str) -> float:
        cleaned = re.sub(r"[^0-9.\-]", "", cell or "")
        try:
            return float(cleaned) if cleaned not in {"", "-", "."} else 0.0
        except ValueError:
            return 0.0

    labels = [r[0].strip() for r in body]
    series = [(name, [number(r[n + 1]) if len(r) > n + 1 else 0.0 for r in body]) for n, name in enumerate(names)]
    return labels, series


def stats(body: str) -> list[tuple[str, str]]:
    out = []
    for line in (body or "").splitlines():
        line = line.strip().lstrip("-*• ").strip()
        if not line:
            continue
        value, _, label = line.partition("|")
        out.append((value.strip(), label.strip()))
    return out[:4]


def table(body: str) -> list[list[str]] | None:
    """A Markdown table in the body, as rows (header first); None when there isn't one."""
    rows = [ln.strip() for ln in (body or "").splitlines() if ln.strip().startswith("|")]
    if len(rows) < 2 or not re.fullmatch(r"\|?[\s:|-]*-[\s:|-]*", rows[1]):
        return None
    cells = [[c.strip() for c in r.strip("|").split("|")] for n, r in enumerate(rows) if n != 1]
    width = max(len(r) for r in cells)
    return [r + [""] * (width - len(r)) for r in cells][:16]


def without_table(body: str) -> str:
    return "\n".join(ln for ln in (body or "").splitlines() if not ln.strip().startswith("|")).strip()


# ----------------------------------------------------------------------------- drawing (share page)

def chart_svg(chart: dict, dark: bool) -> str:
    labels, series = parse_chart(chart)
    ink, muted, grid = ("#f2f0ea", "#b9b6ae", "#3a3936") if dark else ("#1f1e1d", "#6b6963", "#e3e1da")
    width, height, pad_l, pad_b, pad_t = 640, 340, 46, 40, 16
    if not labels:
        return ""
    parts = [f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" font-family="system-ui,sans-serif" '
             f'font-size="13" role="img" aria-label="Chart">']
    if chart["type"] == "pie":
        values = [max(0.0, v) for v in series[0][1]]
        total = sum(values) or 1.0
        cx, cy, r = 170, height / 2, 140
        angle = -math.pi / 2
        for n, v in enumerate(values):
            sweep = v / total * 2 * math.pi
            x1, y1 = cx + r * math.cos(angle), cy + r * math.sin(angle)
            x2, y2 = cx + r * math.cos(angle + sweep), cy + r * math.sin(angle + sweep)
            large = 1 if sweep > math.pi else 0
            color = PALETTE[n % len(PALETTE)]
            if sweep >= 2 * math.pi - 1e-6:
                parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}"/>')
            else:
                parts.append(f'<path d="M{cx},{cy} L{x1:.1f},{y1:.1f} A{r},{r} 0 {large} 1 {x2:.1f},{y2:.1f} Z" fill="{color}"/>')
            angle += sweep
            parts.append(f'<rect x="350" y="{40 + n * 26}" width="14" height="14" rx="3" fill="{color}"/>'
                         f'<text x="372" y="{52 + n * 26}" fill="{ink}">{html.escape(labels[n])} '
                         f'<tspan fill="{muted}">{v / total * 100:.0f}%</tspan></text>')
        return "".join(parts) + "</svg>"
    top = max([v for _, vals in series for v in vals] + [0.0]) or 1.0
    plot_w, plot_h = width - pad_l - 10, height - pad_b - pad_t - (22 if len(series) > 1 else 0)
    y0 = pad_t + plot_h
    for step in range(5):
        y = y0 - plot_h * step / 4
        parts.append(f'<line x1="{pad_l}" x2="{width - 10}" y1="{y:.1f}" y2="{y:.1f}" stroke="{grid}"/>'
                     f'<text x="{pad_l - 8}" y="{y + 4:.1f}" fill="{muted}" text-anchor="end">{_short(top * step / 4)}</text>')
    group = plot_w / len(labels)
    for n, label in enumerate(labels):
        parts.append(f'<text x="{pad_l + group * (n + 0.5):.1f}" y="{y0 + 22}" fill="{muted}" text-anchor="middle">'
                     f'{html.escape(label[:14])}</text>')
    for s, (name, values) in enumerate(series):
        color = PALETTE[s % len(PALETTE)]
        if chart["type"] == "line":
            points = " ".join(f"{pad_l + group * (n + 0.5):.1f},{y0 - plot_h * max(v, 0) / top:.1f}" for n, v in enumerate(values))
            parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3" stroke-linejoin="round"/>')
            for n, v in enumerate(values):
                parts.append(f'<circle cx="{pad_l + group * (n + 0.5):.1f}" cy="{y0 - plot_h * max(v, 0) / top:.1f}" r="4" fill="{color}"/>')
        else:
            bar = group * 0.7 / len(series)
            for n, v in enumerate(values):
                h = plot_h * max(v, 0) / top
                x = pad_l + group * n + group * 0.15 + bar * s
                parts.append(f'<rect x="{x:.1f}" y="{y0 - h:.1f}" width="{bar - 2:.1f}" height="{h:.1f}" rx="3" fill="{color}"/>')
    if len(series) > 1:
        x = pad_l
        for s, (name, _) in enumerate(series):
            parts.append(f'<rect x="{x}" y="{height - 16}" width="12" height="12" rx="3" fill="{PALETTE[s % len(PALETTE)]}"/>'
                         f'<text x="{x + 18}" y="{height - 6}" fill="{ink}">{html.escape(name)}</text>')
            x += 30 + 8 * len(name)
    return "".join(parts) + "</svg>"


def _short(value: float) -> str:
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= size:
            return f"{value / size:.1f}".rstrip("0").rstrip(".") + suffix
    return f"{value:.0f}" if value == int(value) else f"{value:.1f}"


# ----------------------------------------------------------------------------- pictures for PowerPoint

def _public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved or address.is_multicast:
            return False
    return True


def image_bytes(src: str, limit: int = 8_000_000) -> bytes | None:
    """The picture's bytes: decoded when embedded, downloaded (public addresses only) when it's a link."""
    if src.startswith("data:image/"):
        try:
            return base64.b64decode(src.split(",", 1)[1])
        except ValueError:
            return None
    host = urlparse(src).hostname or ""
    if not src.startswith("https://") or not host or not _public_host(host):
        return None
    try:
        import httpx

        with httpx.stream("GET", src, timeout=10, follow_redirects=False,
                          headers={"User-Agent": "Saker/1.0 (+https://saker.llc)"}) as response:
            if response.status_code != 200 or not response.headers.get("content-type", "").startswith("image/"):
                return None
            data = b""
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > limit:
                    return None
            return data
    except Exception:  # noqa: BLE001 - a missing picture leaves a gap, never a broken deck
        return None


def embed(path: str, longest: int = 1600) -> str:
    """A picture file as a compact data URI for a slide (JPEG, or PNG when it has transparency)."""
    from PIL import Image

    with Image.open(path) as img:
        img.thumbnail((longest, longest))
        out = io.BytesIO()
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            img.save(out, "PNG", optimize=True)
            kind = "png"
        else:
            img.convert("RGB").save(out, "JPEG", quality=82, optimize=True)
            kind = "jpeg"
    uri = f"data:image/{kind};base64,{base64.b64encode(out.getvalue()).decode()}"
    if len(uri) > MAX_IMAGE_CHARS and longest > 800:
        return embed(path, longest=longest * 2 // 3)
    return uri


def density(slide: dict) -> float:
    """How much to shrink a slide's text so long text fits (1 = normal). Mirrors densityClass in SlidesEditor.tsx."""
    length = len(slide.get("body") or "") + len(slide.get("right") or "")
    if slide.get("image") or slide.get("chart"):
        length += len(slide.get("body") or "") * 0.6
    return 0.64 if length > 620 else 0.8 if length > 340 else 1.0

