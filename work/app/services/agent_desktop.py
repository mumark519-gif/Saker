"""Saker's own computer: a full Linux desktop in the cloud that Saker uses with mouse, keyboard and screenshots.

For work that needs real desktop apps (a spreadsheet or document app, an image editor, a file manager, apps that
aren't websites). Websites go through Saker's browser, which is faster and more reliable. Each task gets its own
desktop (an isolated E2B sandbox, never the person's machine); it shuts itself down after a while unused. The
person can watch it live and take over from the side panel; the live view is protected by a password that only
the task's owner is given.
"""
from __future__ import annotations

import base64
import io
import logging
import time

from app.core.settings import settings

log = logging.getLogger(__name__)

SCREEN = (1280, 800)
IDLE_SECONDS = 30 * 60
APPS = {"files": "nautilus", "terminal": "xterm", "text editor": "gedit", "spreadsheet": "libreoffice --calc",
        "document": "libreoffice --writer", "presentation": "libreoffice --impress", "browser": "firefox",
        "image editor": "gimp"}
KEYS = {"enter": "enter", "return": "enter", "tab": "tab", "escape": "esc", "esc": "esc", "backspace": "backspace",
        "delete": "delete", "up": "up", "down": "down", "left": "left", "right": "right", "home": "home", "end": "end",
        "pageup": "pageup", "pagedown": "pagedown", "space": "space", "ctrl": "ctrl", "control": "ctrl", "alt": "alt",
        "shift": "shift", "super": "super", "cmd": "ctrl", "meta": "super"}


class DesktopError(RuntimeError):
    """Something went wrong on the desktop; the message is safe to show."""


def available() -> bool:
    if not settings.e2b_api_key:
        return False
    try:
        import e2b_desktop  # noqa: F401
    except ImportError:
        return False
    return True


def _open(agent: dict):
    """This task's desktop: reconnect, or start one with its live view."""
    from e2b_desktop import Sandbox

    desktop_id = agent.get("desktop_id")
    if desktop_id:
        try:
            box = Sandbox.connect(desktop_id, api_key=settings.e2b_api_key)
            box.set_timeout(IDLE_SECONDS)
            return box
        except Exception:  # noqa: BLE001 - it shut down while idle: start a fresh one
            agent.pop("desktop_id", None)
            agent.pop("desktop_view", None)
    try:
        box = Sandbox.create(resolution=SCREEN, timeout=IDLE_SECONDS, api_key=settings.e2b_api_key,
                             metadata={"saker": "desktop"})
        box.stream.start(require_auth=True)
        agent["desktop_id"] = box.sandbox_id
        agent["desktop_view"] = box.stream.get_url(auth_key=box.stream.get_auth_key(), resize="scale")
    except Exception as exc:  # noqa: BLE001
        log.warning("Desktop failed to start (%s)", type(exc).__name__)
        raise DesktopError("Saker's computer couldn't start just now. Try again in a minute.") from exc
    return box


def _shot(box) -> dict:
    from PIL import Image

    raw = box.screenshot()
    image = Image.open(io.BytesIO(bytes(raw))).convert("RGB")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=80)
    return {"media_type": "image/jpeg", "data": base64.b64encode(out.getvalue()).decode()}


def _point(args: dict, name: str = "") -> tuple[int, int]:
    raw = args.get(name or "coordinate") or [args.get("x"), args.get("y")]
    try:
        x, y = int(raw[0]), int(raw[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise DesktopError("Give the position as [x, y] on the 1280x800 screen.") from exc
    if not (0 <= x < SCREEN[0] and 0 <= y < SCREEN[1]):
        raise DesktopError("That position is off the screen (it's 1280x800).")
    return x, y


def act(agent: dict, args: dict) -> tuple[str, dict]:
    """Do one thing on the desktop and look at the result. Returns (text for the model, details incl. screenshot)."""
    action = str(args.get("action") or "screenshot").lower()
    box = _open(agent)
    try:
        done = "Took a screenshot."
        if action in {"click", "left_click"}:
            x, y = _point(args)
            box.left_click(x, y)
            done = f"Clicked at ({x}, {y})."
        elif action == "double_click":
            x, y = _point(args)
            box.double_click(x, y)
            done = f"Double-clicked at ({x}, {y})."
        elif action == "right_click":
            x, y = _point(args)
            box.right_click(x, y)
            done = f"Right-clicked at ({x}, {y})."
        elif action == "move":
            x, y = _point(args)
            box.move_mouse(x, y)
            done = f"Moved the pointer to ({x}, {y})."
        elif action == "drag":
            start, end = _point(args, "start"), _point(args, "end")
            box.drag(start, end)
            done = f"Dragged from {start} to {end}."
        elif action == "type":
            text = str(args.get("text") or "")[:4000]
            box.write(text, chunk_size=50, delay_in_ms=20)
            done = f"Typed {len(text)} characters."
        elif action == "key":
            combo = [KEYS.get(k.strip().lower(), k.strip().lower()) for k in str(args.get("keys") or "").replace("+", " ").split()]
            if not combo or any(not k.isalnum() or len(k) > 12 for k in combo):
                raise DesktopError("Give keys like 'ctrl s', 'enter' or 'alt tab'.")
            box.press(combo if len(combo) > 1 else combo[0])
            done = f"Pressed {' + '.join(combo)}."
        elif action == "scroll":
            if args.get("coordinate") or args.get("x") is not None:
                box.move_mouse(*_point(args))
            direction = "up" if str(args.get("direction") or "down") == "up" else "down"
            amount = max(1, min(15, int(args.get("amount") or 3)))
            box.scroll(direction, amount)
            done = f"Scrolled {direction} {amount}."
        elif action == "open":
            app = str(args.get("app") or "").strip().lower()
            command = APPS.get(app)
            if not command:
                raise DesktopError(f"Open one of: {', '.join(APPS)}.")
            box.commands.run(f"{command} >/dev/null 2>&1 &", background=True)
            time.sleep(3)
            done = f"Opened the {app}."
        elif action == "wait":
            time.sleep(max(1, min(10, int(args.get("seconds") or 2))))
            done = "Waited."
        elif action != "screenshot":
            raise DesktopError("Unknown action. Use screenshot, click, double_click, right_click, move, drag, type, key, "
                               "scroll, open or wait.")
        if action not in {"screenshot", "wait", "open"}:
            time.sleep(0.6)  # let the screen catch up
        shot = _shot(box)
    except DesktopError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.warning("Desktop action failed (%s)", type(exc).__name__)
        raise DesktopError("That didn't work on Saker's computer. Take a screenshot and try another way.") from exc
    return (f"{done} Here is the screen now (1280x800).",
            {"summary": done, "image": shot, "desktop": True})


def view_url(agent: dict) -> str | None:
    """The live, password-protected view of this task's desktop (only ever given to the task's owner)."""
    return agent.get("desktop_view") if agent.get("desktop_id") else None


DESKTOP_SPEC = {
    "name": "computer",
    "description": (
        "Use Saker's own Linux desktop with the mouse and keyboard, for work that needs real desktop apps: a spreadsheet, "
        "document or presentation app (LibreOffice), an image editor (GIMP), a file manager, a terminal, or any app that "
        "isn't a website. For websites use the browser tool instead. The screen is 1280x800; every action returns a "
        "screenshot so you can see the result. Start with action=screenshot or open. The person can watch live and "
        "take over. Files on this desktop are separate from run_python's."),
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["screenshot", "click", "double_click", "right_click", "move", "drag",
                                                    "type", "key", "scroll", "open", "wait"]},
            "coordinate": {"type": "array", "items": {"type": "integer"}, "description": "[x, y] for click, move, scroll"},
            "start": {"type": "array", "items": {"type": "integer"}, "description": "[x, y] where a drag starts"},
            "end": {"type": "array", "items": {"type": "integer"}, "description": "[x, y] where a drag ends"},
            "text": {"type": "string", "description": "What to type"},
            "keys": {"type": "string", "description": "Keys to press together, e.g. 'ctrl s', 'enter', 'alt tab'"},
            "direction": {"type": "string", "enum": ["up", "down"]},
            "amount": {"type": "integer"},
            "app": {"type": "string", "enum": list(APPS)},
            "seconds": {"type": "integer"},
        },
        "required": ["action"],
    },
}
