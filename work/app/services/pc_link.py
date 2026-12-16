"""Computer use on the person's own computer, like Claude's: Saker sees the screen and uses the mouse and keyboard
in any app (Excel, File Explorer, WhatsApp desktop, Photoshop...), through Saker for desktop.

How it fits together:
- Settings → Your computer → Link this computer gives a one-time code and opens saker://computer-link?code=...
  Saker for desktop trades it for a device token (a "pc" row in chrome_devices) and waits on /api/v1/chrome/next,
  the same long-poll the Chrome extension uses.
- Each `control_computer` step is queued here, the app runs it (xcap screenshots, enigo mouse and keyboard) and posts
  the result back. Screenshots come back scaled; Saker clicks in those coordinates and the app maps them to the
  real screen.

Safety: the person turns it on in the app (tray → "Let Saker use this computer"), approves it once per task in
the chat, sees a "Saker is using your computer · Stop" bar while it works, and can stop it any time with
Ctrl+Alt+Esc or the tray. Saker is told never to type passwords or card numbers, and to ask before sending,
posting, buying, deleting or changing settings.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.services import chrome_link
from app.services.chrome_link import ChromeError

STEP_TIMEOUT = 45.0
TYPE_LIMIT = 2000
ACTIONS = {"screenshot", "click", "double_click", "right_click", "move", "drag", "type", "key", "scroll", "open_app",
           "wait"}
_KEY = re.compile(r"^[A-Za-z0-9+_ -]{1,40}$")

SPEC = {
    "name": "control_computer",
    "description": (
        "Use the person's own computer, like they would: see the screen and use the mouse and keyboard in any app "
        "(Excel, Word, File Explorer or Finder, WhatsApp desktop, their design or accounting apps). Use it when the "
        "task needs an app on their computer; for websites use your browser or my_chrome, and for files in their "
        "connected folders my_computer (reading them directly) is faster. Actions: screenshot (see the screen; coordinates you get "
        "are in that image), click / double_click / right_click (x, y), move (x, y), drag (x, y to to_x, to_y), "
        "type (text), key (a key or combo: enter, tab, esc, ctrl+s, cmd+c, alt+tab, win), scroll (x, y, direction "
        "up/down, amount 1-10), open_app (name: e.g. 'Excel', 'Notepad', 'Calculator', 'File Explorer'), wait "
        "(seconds 1-10). Take a screenshot first and after every few steps to check what happened. Never type "
        "passwords, codes or card numbers: ask the person. Before anything that sends, posts, buys, deletes, or "
        "changes system settings, stop and ask the person with ask_user."),
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": sorted(ACTIONS)},
            "x": {"type": "integer"}, "y": {"type": "integer"},
            "to_x": {"type": "integer"}, "to_y": {"type": "integer"},
            "text": {"type": "string"}, "keys": {"type": "string"},
            "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
            "amount": {"type": "integer"}, "name": {"type": "string"}, "seconds": {"type": "integer"},
        },
        "required": ["action"],
    },
}


def enabled(db: Session, username: str) -> bool:
    return chrome_link.enabled(db, username, "pc")


def clean_args(args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    action = str(args.get("action") or "")
    if action not in ACTIONS:
        raise ChromeError("Unknown action.")
    out: dict[str, Any] = {}
    if action in {"click", "double_click", "right_click", "move", "drag", "scroll"}:
        try:
            out["x"], out["y"] = int(args["x"]), int(args["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ChromeError("Give x and y from the latest screenshot.") from exc
        if min(out["x"], out["y"]) < 0 or max(out["x"], out["y"]) > 10_000:
            raise ChromeError("Those coordinates are off the screen. Take a screenshot.")
    if action == "drag":
        try:
            out["to_x"], out["to_y"] = int(args["to_x"]), int(args["to_y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ChromeError("Give to_x and to_y for where to drag to.") from exc
    if action == "type":
        text = str(args.get("text") or "")
        if not text:
            raise ChromeError("Give the text to type.")
        out["text"] = text[:TYPE_LIMIT]
    if action == "key":
        keys = str(args.get("keys") or args.get("text") or "").strip().lower()
        if not _KEY.match(keys):
            raise ChromeError("Give a key or combo, like enter, ctrl+s or alt+tab.")
        out["keys"] = keys
    if action == "scroll":
        out["direction"] = args.get("direction") if args.get("direction") in {"up", "down", "left", "right"} else "down"
        out["amount"] = max(1, min(10, int(args.get("amount") or 3)))
    if action == "open_app":
        name = re.sub(r"[^\w .&+-]", "", str(args.get("name") or "")).strip()[:60]
        if not name:
            raise ChromeError("Give the app's name, like Excel or Notepad.")
        out["name"] = name
    if action == "wait":
        out["seconds"] = max(1, min(10, int(args.get("seconds") or 2)))
    return action, out


def run(db: Session, username: str, args: dict[str, Any]) -> dict[str, Any]:
    action, clean = clean_args(args)
    try:
        device = chrome_link._device(db, username, "pc")  # noqa: SLF001 - same device table as Chrome
    except ChromeError as exc:
        msg = str(exc)
        if "isn't set up" in msg:
            raise ChromeError("Saker for desktop isn't linked on this person's computer. They turn it on in Saker → "
                              "Settings → Your computer.") from exc
        raise ChromeError("The person's computer isn't available: Saker for desktop is closed, the computer is asleep, "
                          "or they switched computer use off in the tray.") from exc
    return chrome_link.queue_and_wait(db, device, username, action, clean, STEP_TIMEOUT, who="the computer")


def describe(action: str, result: dict[str, Any]) -> str:
    parts = []
    if result.get("width") and result.get("height"):
        parts.append(f"Screen {result['width']}x{result['height']} (coordinates are in this size).")
    if result.get("app"):
        parts.append(f"Active window: {result['app']}.")
    if result.get("note"):
        parts.append(str(result["note"]))
    if not parts:
        parts.append("Done." if action != "screenshot" else "Screenshot taken.")
    if action not in {"screenshot", "wait"}:
        parts.append("Take a screenshot to check the result.")
    return " ".join(parts)
