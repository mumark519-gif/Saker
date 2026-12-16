"""Saker for Chrome: Saker works in the person's own Chrome, already signed in to their accounts (like Claude in Chrome).

How it fits together:
- Settings → Saker for Chrome shows a one-time code. The extension (work/chrome-extension) trades it for a device token.
- When a task uses the `my_chrome` tool, the step is queued here (chrome_commands). The extension long-polls
  /api/v1/chrome/next with its token, runs the step in a "Saker" tab group, and posts the result back.
- Plain HTTPS and the database only, so it works with any number of API and worker processes and without Redis.

Safety: Saker only works in tabs it opened itself. The first time a task wants to use a website, the person approves
that site (in the chat); after that the task can use it. Saker is told to ask before buying, sending, posting or
deleting anything, and never to type passwords (the person signs in themselves).
"""
from __future__ import annotations

import hashlib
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
ACTIONS = {"tabs", "open", "read", "click", "type", "scroll", "screenshot", "back", "close", "console"}
TYPE_LIMIT = 4000
KINDS = {"chrome", "pc"}

SPEC = {
    "name": "my_chrome",
    "description": (
        "Work in the person's own Chrome, where they are already signed in (their email, social accounts, shop admin, "
        "bank sites they choose). Use it when the task needs their logged-in accounts; use your own cloud browser for "
        "public pages. Actions: tabs (your open tabs), open (url: opens a new tab in the Saker group), read (tab: the "
        "page's text and its links, buttons and fields, each with a number), click (tab, ref: a number from read), "
        "type (tab, ref, text, submit: true presses Enter), scroll (tab, direction up/down), screenshot (tab), back "
        "(tab), close (tab), console (tab: errors, warnings and failed network requests the page logged since Saker "
        "started using the tab; useful when testing a site). Read before you click or type, and read again after. The first time you use a website the "
        "person approves it. Never type passwords or card numbers: ask the person to sign in or pay themselves. Before "
        "anything that sends, posts, buys, books or deletes, stop and ask the person with ask_user."),
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": sorted(ACTIONS)},
            "url": {"type": "string"}, "tab": {"type": "integer"}, "ref": {"type": "integer"},
            "text": {"type": "string"}, "submit": {"type": "boolean"}, "direction": {"type": "string", "enum": ["up", "down"]},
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
            row.status = "sent"
            db.commit()
            return {"id": row.id, "action": row.action, "args": row.args_json or {}}
        db.rollback()  # end the read, so others can write
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.4)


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


def run(db: Session, username: str, args: dict[str, Any], wait: float = STEP_TIMEOUT) -> dict[str, Any]:
    """Queue one step for the person's Chrome and wait for its result."""
    action = str(args.get("action") or "")
    if action not in ACTIONS:
        raise ChromeError("Unknown action.")
    clean: dict[str, Any] = {}
    if action == "open":
        url = str(args.get("url") or "").strip()
        if not url:
            raise ChromeError("Give a url to open.")
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        if url.startswith(("chrome://", "chrome-extension://", "file:", "javascript:", "data:")):
            raise ChromeError("Saker can only open web pages.")
        clean["url"] = url[:2000]
    for key in ("tab", "ref"):
        if args.get(key) is not None:
            clean[key] = int(args[key])
    if action == "type":
        clean["text"] = str(args.get("text") or "")[:TYPE_LIMIT]
        clean["submit"] = bool(args.get("submit"))
    if action == "scroll":
        clean["direction"] = "up" if args.get("direction") == "up" else "down"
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


def task_status(db: Session, device: ChromeDevice, job_id: str) -> dict[str, Any]:
    """What the side panel shows: status, the last few things Saker did, what it's waiting for, and its answer."""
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
            "draft": str(agent.get("draft") or "")[-1500:], "answer": answer[:6000], "waiting": waiting,
            "url": f"{settings.public_base_url.rstrip('/')}/#/run/{job.id}"}


def stop_task(db: Session, device: ChromeDevice, job_id: str) -> dict[str, Any]:
    from app.services import agent_loop

    job = _owned_job(db, device, job_id)
    if job.status not in {"completed", "cancelled", "failed"}:
        agent_loop.cancel(db, job)
    return task_status(db, device, job_id)
