"""Motion: short animated videos (explainers, promos, social clips) as editable artifacts, like Claude's Motion.

Content is JSON that a small canvas player draws frame by frame, so the same film plays in the viewer, on a share
link and when it's saved as an MP4 (Chromium steps through the frames, ffmpeg encodes them):

{"size": "16:9" | "9:16" | "1:1", "theme": "dark" | "light",
 "scenes": [{"duration": 4, "background": "#262624" | ["#1f1e1d", "#20b486"], "transition": "fade|slide|zoom|none",
             "elements": [{"type": "title|text|caption|emoji|shape|image|counter|bars", "text": "...",
                           "x": 0.5, "y": 0.4, "size": 0.08, "color": "#ffffff", "align": "center",
                           "at": 0.2, "until": 3.5, "enter": "fade|rise|pop|slide-left|slide-right|type|draw|none",
                           "shape": "circle|rect|line", "w": 0.3, "h": 0.2, "src": "https://...",
                           "value": 120, "prefix": "$", "suffix": "%",
                           "items": [{"label": "Q1", "value": 40}]}]}]}

Positions and sizes are fractions of the frame (x, y from the top left; size of the frame's height), times are
seconds from the start of the scene.
"""
from __future__ import annotations

import base64
import html
import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from fastapi import HTTPException

SIZES = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1080, 1080)}
TYPES = {"title", "text", "caption", "emoji", "shape", "image", "counter", "bars"}
ENTERS = {"fade", "rise", "pop", "slide-left", "slide-right", "type", "draw", "none"}
TRANSITIONS = {"fade", "slide", "zoom", "none"}
SHAPES = {"circle", "rect", "line"}
MAX_SCENES, MAX_ELEMENTS, MAX_SECONDS, FPS = 40, 24, 90.0, 30
COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
DEFAULT_SIZE = {"title": 0.09, "text": 0.045, "caption": 0.038, "emoji": 0.16, "counter": 0.14}


def _bad(message: str) -> HTTPException:
    return HTTPException(422, message)


def _num(value: Any, default: float, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(number) or math.isinf(number):
        return default
    return round(min(high, max(low, number)), 4)


def _color(value: Any, default: str) -> str:
    return value if isinstance(value, str) and COLOR.match(value) else default


def _text(value: Any, limit: int = 400) -> str:
    return str(value or "")[:limit]


def _element(raw: Any, theme: str) -> dict | None:
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type") if raw.get("type") in TYPES else "text"
    ink = "#f2f0ea" if theme == "dark" else "#1f1e1d"
    out: dict[str, Any] = {
        "type": kind,
        "x": _num(raw.get("x"), 0.5, -0.5, 1.5),
        "y": _num(raw.get("y"), 0.5, -0.5, 1.5),
        "at": _num(raw.get("at"), 0.0, 0.0, MAX_SECONDS),
        "enter": raw.get("enter") if raw.get("enter") in ENTERS else ("draw" if kind == "bars" else "rise"),
        "color": _color(raw.get("color"), "#20b486" if kind in {"shape", "bars", "counter"} else ink),
    }
    if raw.get("until") is not None:
        out["until"] = _num(raw.get("until"), MAX_SECONDS, 0.0, MAX_SECONDS)
    if kind in DEFAULT_SIZE:
        out["size"] = _num(raw.get("size"), DEFAULT_SIZE[kind], 0.01, 0.6)
    if kind in {"title", "text", "caption", "emoji"}:
        out["text"] = _text(raw.get("text"), 60 if kind == "emoji" else 400)
        out["align"] = raw.get("align") if raw.get("align") in {"left", "center", "right"} else "center"
        out["w"] = _num(raw.get("w"), 0.84, 0.05, 1.0)
    if kind == "shape":
        out["shape"] = raw.get("shape") if raw.get("shape") in SHAPES else "rect"
        out["w"] = _num(raw.get("w"), 0.2, 0.0, 2.0)
        out["h"] = _num(raw.get("h"), 0.2 if out["shape"] != "line" else 0.0, -2.0, 2.0)
        out["fill"] = bool(raw.get("fill", out["shape"] != "line"))
    if kind == "image":
        from app.services.slide_parts import clean_image

        src = clean_image(raw.get("src"))
        if not src:
            return None
        out.update(src=src, w=_num(raw.get("w"), 0.5, 0.02, 1.5), h=_num(raw.get("h"), 0.5, 0.02, 1.5),
                   zoom=bool(raw.get("zoom", False)))
    if kind == "counter":
        out.update(value=_num(raw.get("value"), 100, -1e12, 1e12), prefix=_text(raw.get("prefix"), 8),
                   suffix=_text(raw.get("suffix"), 12), align="center")
    if kind == "bars":
        items = [i for i in (raw.get("items") or []) if isinstance(i, dict)][:12]
        if not items:
            return None
        out["items"] = [{"label": _text(i.get("label"), 24), "value": _num(i.get("value"), 0, 0, 1e12)} for i in items]
        out["w"] = _num(raw.get("w"), 0.7, 0.1, 1.0)
        out["h"] = _num(raw.get("h"), 0.45, 0.05, 1.0)
    return out


def normalize(content: str) -> str:
    """Check and tidy a film. Returns compact JSON. Raises 422 with a plain reason."""
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        raise _bad("A video needs to be JSON with a list of scenes.") from None
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list) or not data["scenes"]:
        raise _bad("A video needs a list of scenes.")
    theme = data.get("theme") if data.get("theme") in {"dark", "light"} else "dark"
    size = data.get("size") if data.get("size") in SIZES else "16:9"
    scenes, total = [], 0.0
    for raw in data["scenes"][:MAX_SCENES]:
        if not isinstance(raw, dict):
            continue
        duration = _num(raw.get("duration"), 4.0, 0.5, 30.0)
        if total + duration > MAX_SECONDS:
            break
        total += duration
        background = raw.get("background")
        if isinstance(background, list):
            stops = [_color(c, "") for c in background[:3]]
            background = [c for c in stops if c] or None
            if background and len(background) == 1:
                background = background[0]
        else:
            background = _color(background, "") or None
        elements = [e for e in (_element(r, theme) for r in (raw.get("elements") or [])[:MAX_ELEMENTS]) if e]
        scene: dict[str, Any] = {"duration": duration,
                                 "transition": raw.get("transition") if raw.get("transition") in TRANSITIONS else "fade",
                                 "elements": elements}
        if background:
            scene["background"] = background
        scenes.append(scene)
    if not scenes:
        raise _bad("A video needs at least one scene.")
    return json.dumps({"size": size, "theme": theme, "scenes": scenes}, ensure_ascii=False, separators=(",", ":"))


def starter() -> str:
    return json.dumps({"size": "16:9", "theme": "dark", "scenes": [
        {"duration": 4, "background": ["#1f1e1d", "#262624"], "elements": [
            {"type": "title", "text": "Untitled video", "y": 0.45},
            {"type": "text", "text": "Made with Saker", "y": 0.6, "at": 0.5, "color": "#20b486"}]}]})


def duration(content: str) -> float:
    return round(sum(s["duration"] for s in json.loads(content)["scenes"]), 2)


def as_text(content: str, limit: int = 30_000) -> str:
    """What Saker reads when it opens the film: its scenes and what's on screen in each."""
    data = json.loads(content)
    lines = [f"Video, {data['size']}, {data['theme']} theme, {duration(content):g} seconds, {len(data['scenes'])} scenes. JSON:",
             json.dumps(data, ensure_ascii=False)]
    return "\n".join(lines)[:limit]


PLAYER_JS = (Path(__file__).with_name("motion_player.js")).read_text(encoding="utf-8")


def page_html(content: str, title: str) -> str:
    """The film with a player (play, pause, scrub, replay, full screen). Served in the sandboxed page host."""
    safe = json.dumps(json.loads(content), ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>
<style>
html, body {{ margin: 0; height: 100%; background: #141413; color: #f2f0ea; font: 13px system-ui, -apple-system, "Segoe UI", sans-serif; }}
.mv {{ height: 100%; display: flex; flex-direction: column; }}
.mv-stage {{ flex: 1; min-height: 0; display: grid; place-items: center; padding: 16px; box-sizing: border-box; }}
.mv-stage canvas {{ max-width: 100%; max-height: 100%; border-radius: 10px; box-shadow: 0 10px 40px rgba(0,0,0,.35); cursor: pointer; }}
.mv-bar {{ display: flex; align-items: center; gap: 12px; padding: 10px 18px 14px; }}
.mv-bar button {{ all: unset; display: grid; place-items: center; width: 32px; height: 32px; border-radius: 8px; cursor: pointer; color: #f2f0ea; }}
.mv-bar button:hover, .mv-bar button:focus-visible {{ background: rgba(255,255,255,.08); }}
.mv-bar input {{ flex: 1; accent-color: #20b486; }}
.mv-time {{ font-variant-numeric: tabular-nums; color: #b9b6ae; min-width: 92px; text-align: right; }}
body.export .mv-bar {{ display: none; }} body.export .mv-stage {{ padding: 0; }}
body.export canvas {{ border-radius: 0; box-shadow: none; }}
</style></head><body>
<div class="mv"><div class="mv-stage"><canvas id="film" aria-label="{html.escape(title)}"></canvas></div>
<div class="mv-bar">
<button id="play" type="button" aria-label="Pause"></button>
<input id="seek" type="range" min="0" step="0.01" value="0" aria-label="Position">
<span class="mv-time" id="time">0:00 / 0:00</span>
<button id="full" type="button" aria-label="Full screen"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg></button>
</div></div>
<script>window.SAKER_MOTION = {safe};</script>
<script>{PLAYER_JS}</script>
</body></html>"""


# ----------------------------------------------------------------------------- MP4

class ExportError(RuntimeError):
    pass


def _ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # noqa: BLE001
        raise ExportError("Saving videos isn't set up on this server yet.") from exc


def export_mp4(content: str, title: str = "Saker video", *, fps: int = FPS, executable: str | None = None) -> bytes:
    """Draws every frame in Chromium and encodes them as an H.264 MP4 (no sound)."""
    data = json.loads(content)
    width, height = SIZES[data["size"]]
    frames = max(1, int(round(duration(content) * fps)))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ExportError("Saving videos isn't set up on this server yet.") from exc
    from app.services.agent_browser import _route

    with tempfile.TemporaryDirectory(prefix="saker-motion-") as folder:
        target = Path(folder) / "film.mp4"
        cmd = [_ffmpeg(), "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg",
               "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", str(target)]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=executable,
                                         args=["--disable-dev-shm-usage", "--force-color-profile=srgb"])
            try:
                page = browser.new_page(viewport={"width": width, "height": height})
                page.route("**/*", _route)
                page.set_content(page_html(content, title), wait_until="load", timeout=30_000)
                page.evaluate("() => { document.body.classList.add('export'); return window.sakerMotion.ready(); }")
                encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    for start in range(0, frames, 15):
                        times = [i / fps for i in range(start, min(frames, start + 15))]
                        shots = page.evaluate("(ts) => ts.map(t => window.sakerMotion.jpeg(t))", times)
                        for t, shot in zip(times, shots):
                            if shot:
                                encoder.stdin.write(base64.b64decode(shot.split(",", 1)[1]))
                            else:  # a picture from another site taints the canvas: take a screenshot instead
                                page.evaluate("(t) => window.sakerMotion.draw(t)", t)
                                encoder.stdin.write(page.locator("#film").screenshot(type="jpeg", quality=90))
                    encoder.stdin.close()
                except BrokenPipeError:
                    pass
                finally:
                    code = encoder.wait(timeout=300)
            finally:
                browser.close()
        if code != 0 or not target.is_file() or target.stat().st_size == 0:
            raise ExportError("The video couldn't be saved. Try again in a moment.")
        return target.read_bytes()
