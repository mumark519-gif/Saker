"""Saker for Chrome: Saker works in the person's own Chrome, already signed in to their accounts (like Claude in Chrome).

How it fits together:
- Settings → Saker for Chrome shows a one-time code. The extension (work/chrome-extension) trades it for a device token.
- When a task uses the `my_chrome` tool, the step is queued here (chrome_commands). The extension long-polls
  /api/v1/chrome/next with its token, runs the step in a "Saker" tab group, and posts the result back.
- Plain HTTPS and the database only, so it works with any number of API and worker processes and without Redis.

Safety: Saker only works in tabs it opened itself. The first time a task wants to use a website, the person approves
that site (in the chat); after that the task can use it. A step that sends, posts, buys, books, deletes or submits
something waits for the person's OK (needs_ok), and the extension checks the element again right before acting. It never
types passwords or card numbers (the person signs in and pays themselves).
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models import ChromeCommand, ChromeDevice

CODE_MINUTES = 10
ONLINE_SECONDS = 90
STEP_TIMEOUT = 60.0
POLL_SECONDS = 25.0
ACTIONS = {"tabs", "open", "navigate", "read", "find", "page_text", "click", "type", "key", "hover", "select", "scroll",
           "wait", "screenshot", "back", "forward", "close", "console", "network", "batch"}
STEP_ACTIONS = ACTIONS - {"batch", "tabs"}  # what a batch may contain
BATCH_LIMIT = 12
TYPE_LIMIT = 4000
KINDS = {"chrome", "pc"}

SPEC = {
    "name": "my_chrome",
    "description": (
        "Work in the person's own Chrome, where they are already signed in (their email, social accounts, shop admin, "
        "bank sites they choose). Use it when the task needs their logged-in accounts or the tab they shared; use your "
        "own cloud browser for public pages.\n"
        "Reading: read (tab: the page's text, headings, and every link, button and field with a ref number and its state), "
        "find (tab, query: only the parts and refs that match, e.g. \"search box\" or \"Add to cart\"; cheaper than read "
        "on big pages), page_text (tab: just the main readable text, for articles and long documents), screenshot (tab: "
        "look at it when the layout, images or charts matter), console (tab: errors and failed requests), network (tab: "
        "recent requests with method, status and address).\n"
        "Acting: click (tab, ref; or x and y in CSS pixels from a screenshot when there's no ref, e.g. a map or canvas), "
        "type (tab, ref, text, submit: true presses Enter), key (tab, keys: e.g. \"Escape\", \"Tab\", \"ArrowDown\", "
        "\"Enter\", \"ctrl+a\"; optional ref to focus first), hover (tab, ref: opens menus that show on hover), select "
        "(tab, ref, option: picks a dropdown option by its text, or ticks/unticks a checkbox with option \"on\"/\"off\"), "
        "scroll (tab, direction up/down; or ref to bring that element into view), wait (tab, seconds up to 10: for pages "
        "that load slowly).\n"
        "Tabs: tabs (your open tabs), open (url: a new tab in the Saker group), navigate (tab, url: go there in the same "
        "tab), back (tab), forward (tab), close (tab).\n"
        "batch (steps: a list of up to 12 steps like {\"action\":\"type\",\"tab\":5,\"ref\":3,\"text\":\"hello\"}) runs them "
        "in order in one go and returns the page after the last one; use it for form filling and other steps whose refs "
        "you already know. It stops at the first step that fails.\n"
        "Parts of a page that come from another website (booking calendars, embedded forms, payment boxes, cookie notices) "
        "are read too: their refs start at 1001 and work like any other ref.\n"
        "Steps that change the page return the page again, so you rarely need a separate read. The first time you use a "
        "website the person approves it. Never type passwords or card numbers: ask the person to sign in or pay "
        "themselves. Steps that send, post, buy, book, delete or submit wait for the person's OK automatically: prepare "
        "everything first, then take that last step on its own (not in a batch). Never get around it with another key or "
        "click, and don't ask with ask_user as well."),
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": sorted(ACTIONS)},
            "url": {"type": "string"}, "tab": {"type": "integer"}, "ref": {"type": "integer"},
            "text": {"type": "string"}, "submit": {"type": "boolean"}, "direction": {"type": "string", "enum": ["up", "down"]},
            "query": {"type": "string"}, "keys": {"type": "string"}, "option": {"type": "string"},
            "x": {"type": "number"}, "y": {"type": "number"}, "seconds": {"type": "number"},
            "steps": {"type": "array", "items": {"type": "object"}},
        },
        "required": ["action"],
    },
}


class ChromeError(RuntimeError):
    """Safe to show and to give the model."""


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


# ----------------------------------------------------------------------------- pairing

def new_code(db: Session, username: str, kind: str = "chrome") -> str:
    """A one-time code to link a device (the extension, or Saker for desktop). Expires in 10 minutes."""
    kind = kind if kind in KINDS else "chrome"
    code = "-".join(secrets.token_hex(2).upper() for _ in range(3))  # e.g. 4F2A-91C0-7B3E
    db.query(ChromeDevice).filter(ChromeDevice.username == username, ChromeDevice.token_hash.is_(None),
                                  ChromeDevice.kind == kind).delete()
    db.add(ChromeDevice(id=uuid4().hex, username=username, name="Chrome" if kind == "chrome" else "Computer", kind=kind,
                        code_hash=_hash(code), code_expires_at=_now() + timedelta(minutes=CODE_MINUTES), created_at=_now()))
    db.commit()
    return code


def pair(db: Session, code: str, name: str) -> str:
    """Trade a code for a device token (shown once to the extension, stored only as a hash)."""
    clean = code.strip().upper().replace(" ", "")
    row = db.query(ChromeDevice).filter(ChromeDevice.code_hash == _hash(clean), ChromeDevice.token_hash.is_(None)).first()
    if row is None or (_aware(row.code_expires_at) or _now()) < _now():
        raise ChromeError("That code didn't work. Get a new one in Saker → Settings → Saker for Chrome.")
    token = secrets.token_urlsafe(32)
    row.token_hash, row.code_hash, row.code_expires_at = _hash(token), None, None
    row.name = (name or "Chrome").strip()[:120] or "Chrome"
    row.last_seen_at = _now()
    db.commit()
    return token


def device_for(db: Session, token: str) -> ChromeDevice:
    row = db.query(ChromeDevice).filter(ChromeDevice.token_hash == _hash(token or "")).first() if token else None
    if row is None:
        raise ChromeError("This Chrome isn't linked any more. Link it again from Saker → Settings.")
    return row


def devices(db: Session, username: str) -> list[dict[str, Any]]:
    rows = (db.query(ChromeDevice).filter(ChromeDevice.username == username, ChromeDevice.token_hash.isnot(None))
            .order_by(ChromeDevice.created_at.desc()).all())
    return [{"id": r.id, "name": r.name, "kind": r.kind or "chrome", "online": _online(r),
             "last_seen_at": r.last_seen_at.isoformat() if r.last_seen_at else None} for r in rows]


def unlink(db: Session, username: str, device_id: str) -> None:
    db.query(ChromeCommand).filter(ChromeCommand.device_id == device_id, ChromeCommand.username == username).delete()
    db.query(ChromeDevice).filter(ChromeDevice.id == device_id, ChromeDevice.username == username).delete()
    db.commit()


def _online(row: ChromeDevice) -> bool:
    seen = _aware(row.last_seen_at)
    return bool(seen and (_now() - seen).total_seconds() < ONLINE_SECONDS)


def enabled(db: Session, username: str, kind: str = "chrome") -> bool:
    return db.query(ChromeDevice.id).filter(ChromeDevice.username == username, ChromeDevice.token_hash.isnot(None),
                                            ChromeDevice.kind == kind).first() is not None


# ----------------------------------------------------------------------------- the extension's side

def next_command(db: Session, device: ChromeDevice, wait: float = 25.0) -> dict[str, Any] | None:
    """Long-poll: the oldest queued step for this browser, or None after ``wait`` seconds.
    Writes only when there's something to write (seen once, a step handed out), so it never holds the database."""
    device_id = device.id
    device.last_seen_at = _now()
    db.commit()
    deadline = time.monotonic() + wait
    while True:
        row = (db.query(ChromeCommand).filter(ChromeCommand.device_id == device_id, ChromeCommand.status == "queued")
               .order_by(ChromeCommand.created_at).first())
        if row is not None:
            step = {"id": row.id, "action": row.action, "args": row.args_json or {}}
            # Claimed in one statement: two waiting connections from the same Chrome never both get (and run) a step.
            claimed = (db.query(ChromeCommand).filter(ChromeCommand.id == step["id"], ChromeCommand.status == "queued")
                       .update({"status": "sent"}, synchronize_session=False))
            db.commit()
            if claimed:
                return step
            continue
        db.rollback()  # end the read, so others can write
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.4)


def has_command(db: Session, device_id: str) -> bool:
    return db.query(ChromeCommand.id).filter(ChromeCommand.device_id == device_id, ChromeCommand.status == "queued").first() is not None


def account_name(db: Session, username: str) -> str:
    from app.models import User

    user = db.query(User).filter(User.username == username).first()
    return str(getattr(user, "email", None) or username)


def finish(db: Session, device: ChromeDevice, command_id: str, ok: bool, result: dict[str, Any]) -> None:
    row = db.get(ChromeCommand, command_id)
    if row is None or row.device_id != device.id:
        raise ChromeError("Unknown step.")
    row.status = "done" if ok else "error"
    row.result_json = _trim(result)
    row.done_at = _now()
    device.last_seen_at = _now()
    db.commit()


def _trim(result: dict[str, Any]) -> dict[str, Any]:
    out = dict(result or {})
    if isinstance(out.get("text"), str):
        out["text"] = out["text"][:40_000]
    if isinstance(out.get("image"), str) and len(out["image"]) > 3_000_000:
        out["image"] = None
        out["note"] = "The screenshot was too large to send."
    return out


# ----------------------------------------------------------------------------- Saker's side

def _device(db: Session, username: str, kind: str = "chrome") -> ChromeDevice:
    rows = (db.query(ChromeDevice).filter(ChromeDevice.username == username, ChromeDevice.token_hash.isnot(None),
                                          ChromeDevice.kind == kind)
            .order_by(ChromeDevice.last_seen_at.desc()).all())
    if not rows:
        raise ChromeError("Saker for Chrome isn't set up. The person installs the extension and links it in Saker → "
                          "Settings → Saker for Chrome. Use your own browser for now, or ask them to set it up.")
    online = [r for r in rows if _online(r)]
    if not online:
        raise ChromeError("The person's Chrome isn't open (or the extension is paused). Ask them to open Chrome, or use your own browser.")
    return online[0]


def site_of(url: str) -> str:
    host = (urlparse(url if "://" in url else f"https://{url}").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _web_url(value: Any) -> str:
    url = str(value or "").strip()
    if not url:
        raise ChromeError("Give a url.")
    if url.startswith(("chrome://", "chrome-extension://", "file:", "javascript:", "data:", "about:", "view-source:")):
        raise ChromeError("Saker can only open web pages.")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url[:2000]


def clean_step(args: dict[str, Any], *, inside_batch: bool = False) -> tuple[str, dict[str, Any]]:
    """Check one step and keep only what the extension needs. Raises ChromeError."""
    action = str(args.get("action") or "")
    if action not in (STEP_ACTIONS if inside_batch else ACTIONS):
        raise ChromeError(f"Unknown action{f' in a batch: {action}' if inside_batch else ''}.")
    clean: dict[str, Any] = {}
    if action in {"open", "navigate"}:
        clean["url"] = _web_url(args.get("url"))
    for key in ("tab", "ref"):
        if args.get(key) is not None:
            try:
                clean[key] = int(args[key])
            except (TypeError, ValueError) as exc:
                raise ChromeError(f"{key} must be a number.") from exc
    if action not in {"tabs", "open", "batch"} and "tab" not in clean:
        raise ChromeError("Say which tab (a number from tabs, open or the tab the person shared).")
    if action in {"click", "type", "hover", "select"} and "ref" not in clean and not (action == "click" and args.get("x") is not None):
        raise ChromeError("Give the ref of the element (from read or find).")
    if action == "click" and "ref" not in clean:
        try:
            clean["x"], clean["y"] = round(float(args["x"]), 1), round(float(args.get("y")), 1)
        except (TypeError, ValueError, KeyError) as exc:
            raise ChromeError("Give x and y in CSS pixels, or a ref.") from exc
    if action == "type":
        clean["text"] = str(args.get("text") or "")[:TYPE_LIMIT]
        clean["submit"] = bool(args.get("submit"))
    if action == "find":
        clean["query"] = str(args.get("query") or args.get("text") or "").strip()[:200]
        if not clean["query"]:
            raise ChromeError("Say what to find.")
    if action == "key":
        keys = str(args.get("keys") or args.get("text") or "").strip()[:60]
        if not keys:
            raise ChromeError("Say which key to press, e.g. Escape or ctrl+a.")
        clean["keys"] = keys
    if action == "select":
        clean["option"] = str(args.get("option") or args.get("text") or "").strip()[:300]
        if not clean["option"]:
            raise ChromeError("Say which option to pick.")
    if action == "scroll":
        clean["direction"] = "up" if args.get("direction") == "up" else "down"
    if action == "wait":
        try:
            clean["seconds"] = max(0.5, min(10.0, float(args.get("seconds") or 2)))
        except (TypeError, ValueError):
            clean["seconds"] = 2.0
    if action == "batch":
        steps = args.get("steps")
        if not isinstance(steps, list) or not steps:
            raise ChromeError("Give steps: a list of steps to run in order.")
        if len(steps) > BATCH_LIMIT:
            raise ChromeError(f"A batch can hold up to {BATCH_LIMIT} steps.")
        clean["steps"] = []
        for number, step in enumerate(steps, 1):
            try:
                name, cleaned = clean_step(step if isinstance(step, dict) else {}, inside_batch=True)
            except ChromeError as exc:
                raise ChromeError(f"Step {number}: {exc}") from exc
            clean["steps"].append({"action": name, **cleaned})
    return action, clean


def urls_in(args: dict[str, Any]) -> list[str]:
    """Every web address a step (or a batch) would go to: each new site needs the person's OK."""
    found = [str(args.get("url") or "")] if str(args.get("action") or "") in {"open", "navigate"} else []
    for step in args.get("steps") or [] if str(args.get("action") or "") == "batch" else []:
        if isinstance(step, dict) and str(step.get("action") or "") in {"open", "navigate"}:
            found.append(str(step.get("url") or ""))
    return [u for u in found if u]


COMMIT_KEYS = re.compile(r"(^|\+)\s*(enter|return|space|delete|backspace)\s*$", re.I)
COMMIT_NAMES = re.compile(r"(?<![a-z])(publish|post|tweet|share|send|submit|pay|buy|purchase|place (your )?order|order now|book|reserve|"
                          r"subscribe|donate|transfer|withdraw|delete|remove|confirm|unsubscribe|close account|deactivate)(?![a-z])", re.I)


def needs_ok(db: Session, username: str, args: dict[str, Any], seen: str = "") -> str | None:
    """If this step sends, posts, buys, deletes or submits something, what the person approves; otherwise None.
    The extension looks at the real element (tools.js, commitLabel) and checks it again when the step runs.
    ``seen`` is the page as Saker last read it, for extensions before 1.6 that can't look."""
    action = str(args.get("action") or "")
    if not (action == "click" or (action == "type" and args.get("submit"))
            or (action == "key" and COMMIT_KEYS.search(str(args.get("keys") or args.get("text") or "")))):
        return None
    _, clean = clean_step(args)
    step = {k: v for k, v in clean.items() if k not in {"tab", "text"}}
    try:
        found = queue_and_wait(db, _device(db, username), username, "check", {"tab": clean["tab"], "step": {"action": action, **step}})
        return str(found.get("needs_ok") or "")[:200] or None
    except ChromeError as exc:
        if "Unknown step" not in str(exc):
            raise
    line = next((ln for ln in reversed(seen.splitlines()) if ln.startswith(f"[{clean.get('ref')}] ")), "")
    if action == "click":
        kind, _, name = line.partition("] ")[2].partition(": ")
        name = re.split(r" \(| → | \[", name)[0].strip()
        return f'Click "{name[:60]}" in your Chrome' if kind != "link" and "field" not in kind and COMMIT_NAMES.search(name) else None
    return None if "search" in line.lower() else "Submit what's typed in your Chrome"


def run(db: Session, username: str, args: dict[str, Any], wait: float = STEP_TIMEOUT, *,
        job_id: str | None = None, approved: str | None = None) -> dict[str, Any]:
    """Queue one step (or a batch) for the person's Chrome and wait for its result. ``approved`` is what the person
    said yes to: the extension refuses a step that sends, buys, deletes or submits anything else."""
    action, clean = clean_step(args)
    clean["guard"] = True
    if approved:
        clean["ok"] = approved
    if job_id:
        clean["job"] = job_id  # lets the page's Stop button stop this task
    if action == "wait":
        wait = max(wait, clean["seconds"] + 30)
    if action == "batch":
        wait = max(wait, 30.0 * len(clean["steps"]))
    return queue_and_wait(db, _device(db, username), username, action, clean, wait)


def queue_and_wait(db: Session, device: ChromeDevice, username: str, action: str, clean: dict[str, Any],
                   wait: float = STEP_TIMEOUT, *, who: str = "Chrome") -> dict[str, Any]:
    """Queue one step for a linked device and wait for its answer."""
    row = ChromeCommand(id=uuid4().hex, device_id=device.id, username=username, action=action, args_json=clean,
                        status="queued", created_at=_now())
    db.add(row)
    db.commit()
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        time.sleep(0.4)
        db.commit()  # end the read transaction each time, so the extension's answer can be written and seen
        fresh = db.get(ChromeCommand, row.id)
        if fresh is not None and fresh.status in {"done", "error"}:
            result = dict(fresh.result_json or {})
            db.delete(fresh)
            db.commit()
            if fresh.status == "error":
                raise ChromeError(str(result.get("error") or f"That didn't work in {who}."))
            return result
    fresh = db.get(ChromeCommand, row.id)
    if fresh is not None:
        db.delete(fresh)
        db.commit()
    raise ChromeError(f"{who} didn't answer in time. It may be busy or asleep; try again.")


def describe(result: dict[str, Any]) -> str:
    """The result as text for Saker."""
    parts = []
    if result.get("tabs") is not None:
        parts.append("Your tabs (Saker group):\n" + "\n".join(f"- tab {t['id']}: {t.get('title', '')} — {t.get('url', '')}"
                                                               for t in result["tabs"]) if result["tabs"] else "No Saker tabs open.")
    if result.get("steps"):
        parts.append("Steps:\n" + "\n".join(f"{i}. {st.get('action', '')}: {'done' if st.get('ok') else 'failed'}"
                                             f"{' — ' + str(st['note'])[:300] if st.get('note') else ''}"
                                             for i, st in enumerate(result["steps"], 1)))
    if result.get("tab") is not None:
        parts.append(f"tab {result['tab']}: {result.get('title', '')} — {result.get('url', '')}")
    if result.get("text"):
        parts.append(str(result["text"]))
    if result.get("note"):
        parts.append(str(result["note"]))
    return "\n".join(parts).strip() or "Done."


# ---------------------------------------------------------------- tasks started from the side panel

def _panel_project(db: Session, username: str) -> str:
    """The person's most recently used project, or a new "Personal" one (what the app does on first start)."""
    from app.models import Project

    row = (db.query(Project).filter(Project.username == username)
           .order_by(Project.updated_at.desc().nullslast(), Project.created_at.desc()).first())
    if row is not None:
        return row.id
    project = Project(id=uuid4().hex, username=username, name="Personal", description="")
    db.add(project)
    db.commit()
    return project.id


PLAN_FIRST = ("\n\n(Plan first: before acting, write a short numbered plan and ask me to approve it with ask_user. After I "
              "approve, carry it out on your own without asking again, except before anything that sends, posts, buys, "
              "books or deletes.)")


def start_task(db: Session, device: ChromeDevice, goal: str, tab: dict[str, Any] | None,
               time_zone: str | None = None, *, tabs: list[dict[str, Any]] | None = None, mode: str = "act",
               model: str | None = None) -> dict[str, Any]:
    from app.core.settings import settings
    from app.enterprise.billing.service import require_feature_http
    from app.services import agent_loop, work_usage

    goal = (goal or "").strip()
    if not goal:
        raise ValueError("Tell Saker what to do.")
    require_feature_http(db, device.username, "work")
    work_usage.require_task_available(db, device.username)
    if model and model != "auto":
        from app.services.work_models import person_plan, require_plan

        require_plan(model, person_plan(db, device.username))  # PermissionError: Fable and Astra are on Max and above
    shared: list[dict[str, Any]] = []
    for t in ([tab] if tab else []) + list(tabs or []):
        if t and t.get("id") is not None and all(int(s["id"]) != int(t["id"]) for s in shared):
            shared.append(t)
    full = goal
    if len(shared) == 1:
        t = shared[0]
        title = str(t.get("title") or "").strip()[:200]
        url = str(t.get("url") or "").strip()[:500]
        full = (f"{goal}\n\n(I started this from Chrome, on the tab \"{title or url}\" ({url}). I shared that tab with you: "
                f"use my_chrome with tab {int(t['id'])} to read it and act on it. Ask before going to other websites.)")
    elif shared:
        listed = "\n".join(f"- tab {int(t['id'])}: \"{str(t.get('title') or '').strip()[:120]}\" ({str(t.get('url') or '').strip()[:300]})"
                           for t in shared[:12])
        full = (f"{goal}\n\n(I started this from Chrome and shared these tabs with you. Use my_chrome with the tab number "
                f"to read and act on each one; the first is the one I was looking at. Ask before going to other websites.)\n{listed}")
    if mode == "plan":
        full += PLAN_FIRST
    job = agent_loop.create(db, device.username, _panel_project(db, device.username), full, title=goal[:120],
                            time_zone=time_zone, mode="together" if mode == "ask" else "autonomous",
                            model_choice=(model or None))
    return {"id": job.id, "title": job.title, "url": f"{settings.public_base_url.rstrip('/')}/#/run/{job.id}"}


def _owned_job(db: Session, device: ChromeDevice, job_id: str):
    from app.models import WorkJob

    job = db.query(WorkJob).filter(WorkJob.id == job_id, WorkJob.username == device.username).first()
    if job is None:
        raise LookupError("Task not found.")
    return job


NOTES = ("\n\n(I started this from Chrome", "\n\n(Plan first:", "\n\n(I'm on the tab", "\n\n(I shared these tabs")


def _shown(text: str) -> str:
    """What the person typed, without the notes the panel adds for Saker."""
    cut = min((i for i in (text.find(n) for n in NOTES) if i >= 0), default=len(text))
    return text[:cut].strip()


def _turns(transcript: list[dict[str, Any]], limit: int = 12) -> list[dict[str, Any]]:
    """The chat as the side panel shows it: each message, what Saker did for it, and its answer."""
    turns: list[dict[str, Any]] = []
    for entry in transcript:
        kind = entry.get("type")
        if kind == "user":
            turns.append({"user": _shown(str(entry.get("text") or ""))[:4000], "steps": [], "answer": ""})
            continue
        if not turns:
            turns.append({"user": "", "steps": [], "answer": ""})
        turn = turns[-1]
        if kind in {"tool", "approval"} and entry.get("label"):
            step = {"label": str(entry["label"])[:160], "status": str(entry.get("status") or "")}
            sources = [{"title": str(x.get("title") or "")[:120], "url": str(x.get("url") or "")[:500]}
                       for x in (entry.get("sources") or [])[:8] if isinstance(x, dict) and x.get("url")]
            if sources:
                step["sources"] = sources
            turn["steps"].append(step)
        elif kind == "text":
            turn["answer"] = (turn["answer"] + "\n\n" + str(entry.get("text") or "")).strip()[:12000]
        elif kind == "question":
            turn["steps"].append({"label": "Asked you: " + str(entry.get("text") or "")[:300], "status": str(entry.get("status") or "")})
        elif kind == "file" or entry.get("files"):
            for f in entry.get("files") or [entry]:
                if isinstance(f, dict) and f.get("title"):
                    turn.setdefault("files", []).append(str(f["title"])[:120])
    for turn in turns:
        turn["steps"] = turn["steps"][-25:]
    return turns[-limit:]


def task_status(db: Session, device: ChromeDevice, job_id: str) -> dict[str, Any]:
    """What the side panel shows: status, the chat so far, what it's waiting for, and the latest answer."""
    from app.core.settings import settings
    from app.services import agent_loop

    job = _owned_job(db, device, job_id)
    agent = agent_loop.state(job)
    transcript = agent.get("transcript") or []
    last_user = max((i for i, e in enumerate(transcript) if e.get("type") == "user"), default=-1)
    after = transcript[last_user + 1:]
    activity = [str(e.get("label") or "")[:160] for e in after if e.get("type") in {"tool", "approval"} and e.get("label")]
    answer = "\n\n".join(str(e.get("text") or "") for e in after if e.get("type") == "text").strip()
    pending = agent.get("pending") or None
    waiting = None
    if pending:
        entry = next((e for e in transcript if e.get("id") == pending.get("entry")), {})
        waiting = {"kind": pending.get("kind"), "text": str(entry.get("text") or entry.get("label") or "")[:500]}
    return {"id": job.id, "title": job.title or job.goal[:120], "status": job.status, "activity": activity[-6:],
            "draft": str(agent.get("draft") or "")[-3000:], "answer": answer[:6000], "waiting": waiting,
            "turns": _turns(transcript), "error": str(job.error or "")[:400] if job.status == "failed" else "", "url": f"{settings.public_base_url.rstrip('/')}/#/run/{job.id}"}


def reply_task(db: Session, device: ChromeDevice, job_id: str, text: str, tab: dict[str, Any] | None = None,
               time_zone: str | None = None, model: str | None = None) -> dict[str, Any]:
    """A follow-up from the side panel (or the answer to Saker's question), in the same chat."""
    from app.enterprise.billing.service import require_feature_http
    from app.services import agent_loop, work_usage

    job = _owned_job(db, device, job_id)
    require_feature_http(db, device.username, "work")
    text = (text or "").strip()
    if not text:
        raise ValueError("Write a message first.")
    if job.status in {"completed", "failed", "cancelled"}:
        work_usage.require_task_available(db, device.username)
    if model and model != "auto":
        from app.services.work_models import person_plan, require_plan

        require_plan(model, person_plan(db, device.username))
    full = text
    if tab and tab.get("id") is not None:
        title = str(tab.get("title") or "").strip()[:200]
        url = str(tab.get("url") or "").strip()[:500]
        full = (f"{text}\n\n(I'm on the tab \"{title or url}\" ({url}) now, shared with you as tab {int(tab['id'])}: "
                "use my_chrome with that tab if this is about the page.)")
    agent_loop.reply(db, job, full, model_choice=(model if model and model != "auto" else None), time_zone=time_zone)
    return task_status(db, device, job_id)


def decide_task(db: Session, device: ChromeDevice, job_id: str, approve: bool) -> dict[str, Any]:
    """Approve or decline what Saker is waiting on, from the side panel."""
    from app.services import agent_loop

    job = _owned_job(db, device, job_id)
    agent_loop.decide(db, job, approve=approve)
    return task_status(db, device, job_id)


def stop_task(db: Session, device: ChromeDevice, job_id: str) -> dict[str, Any]:
    from app.services import agent_loop

    job = _owned_job(db, device, job_id)
    if job.status not in {"completed", "cancelled", "failed"}:
        agent_loop.cancel(db, job)
    return task_status(db, device, job_id)
