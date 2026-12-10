"""The person's own computer, for Saker Work: folders they connected with Saker Connect.

Saker Connect is set up once in Saker Code (a small script the person runs in a folder). The folder then belongs to
their Saker account in both products. Saker Work reaches it through Saker Code's internal API, signed with
SAKER_INTERNAL_TOKEN and scoped to the person's verified email. Listing, reading and searching are free; writing a
file or running a command on their computer always waits for the person's OK, in every mode.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.settings import settings

log = logging.getLogger(__name__)

READ_ACTIONS = {"folders", "tree", "read", "search"}
WRITE_ACTIONS = {"write", "mkdir", "run"}
MAX_TEXT = 40_000
SETUP_HINT = ("No folder on the person's computer is connected. To connect one, they open Saker Code → Settings → "
              "Saker Connect, copy the one-line command and run it in the folder (Node 22 or newer). Then ask again.")

SPEC = {
    "name": "my_computer",
    "description": (
        "Use folders on the person's own computer that they connected with Saker Connect. action=folders lists them "
        "(and whether the computer is online). With folder (an id from folders): tree lists files, read reads one "
        "(path), search finds text (query), write saves a file (path, content), mkdir makes a folder (path), run runs "
        "a command in that folder (command), e.g. a build, tests or a script. write, mkdir and run change their real "
        "computer, so the person approves each one. Paths are relative to the folder. Prefer your cloud computer for "
        "scratch work; use theirs when the work is about their files or must happen there."),
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": sorted(READ_ACTIONS | WRITE_ACTIONS)},
            "folder": {"type": "string"},
            "path": {"type": "string"},
            "query": {"type": "string"},
            "content": {"type": "string"},
            "command": {"type": "string"},
        },
        "required": ["action"],
    },
}


class ComputerError(RuntimeError):
    """Safe to show and to give the model."""


def enabled() -> bool:
    return bool(settings.saker_billing_api_url and settings.saker_internal_token)


def _email(db: Session, username: str) -> str:
    from app.enterprise.billing.shared import _email as verified_email

    email = verified_email(db, username)
    if not email:
        raise ComputerError("Verify your email first: your computer is linked to your verified Saker account.")
    return email


def _base() -> str:
    return settings.saker_billing_api_url.rstrip("/")


def _headers() -> dict[str, str]:
    return {"X-Saker-Internal-Token": settings.saker_internal_token}


def folders(db: Session, username: str) -> list[dict[str, Any]]:
    try:
        response = httpx.get(f"{_base()}/api/internal/computer/folders", params={"email": _email(db, username)},
                             headers=_headers(), timeout=10.0)
        response.raise_for_status()
        return list(response.json().get("folders") or [])
    except ComputerError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.warning("Couldn't list connected folders (%s)", type(exc).__name__)
        raise ComputerError("Couldn't reach Saker Connect right now. Try again in a moment.") from exc


def call(db: Session, username: str, folder: str, op: str, args: dict[str, Any]) -> Any:
    timeout = 320.0 if op == "exec" else 75.0
    try:
        response = httpx.post(f"{_base()}/api/internal/computer/call", headers=_headers(), timeout=timeout,
                              json={"email": _email(db, username), "folder_id": folder, "op": op, "args": args})
    except ComputerError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ComputerError("Couldn't reach your computer. Check that Saker Connect is running in the folder.") from exc
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except Exception:  # noqa: BLE001
            detail = None
        raise ComputerError(str(detail) if isinstance(detail, str) else "That didn't work on your computer.")
    return response.json().get("result")


def needs_ok(args: dict) -> bool:
    return str(args.get("action") or "") in WRITE_ACTIONS


def label(args: dict) -> str:
    action = str(args.get("action") or "")
    if action == "run":
        return "Run a command on your computer"
    if action == "write":
        return f"Save {str(args.get('path') or 'a file')[:80]} on your computer"
    if action == "mkdir":
        return f"Make the folder {str(args.get('path') or '')[:80]} on your computer"
    return "Use your computer"


def run(db: Session, username: str, args: dict) -> tuple[str, dict]:
    """Do one my_computer action. Returns (text for the model, what the step shows)."""
    import json

    action = str(args.get("action") or "")
    if action == "folders":
        found = folders(db, username)
        if not found:
            return SETUP_HINT, {"summary": "No folder connected"}
        lines = [f"- {f['name']} (folder={f['id']}, {f['path']}): {'online' if f['online'] else 'offline: Saker Connect is not running'}"
                 for f in found]
        return "Connected folders:\n" + "\n".join(lines), {"summary": f"{len(found)} folder{'s' if len(found) != 1 else ''}"}
    folder = str(args.get("folder") or "").strip()
    if not folder:
        raise ComputerError("Pick a folder first: call my_computer with action=folders.")
    path = str(args.get("path") or "").strip().lstrip("/")
    if action == "tree":
        result = call(db, username, folder, "tree", {})
        return json.dumps(result, ensure_ascii=False)[:MAX_TEXT], {"summary": "Looked at the files"}
    if action == "read":
        result = call(db, username, folder, "read", {"path": path})
        content = result.get("content", result) if isinstance(result, dict) else result
        return str(content)[:MAX_TEXT], {"summary": path}
    if action == "search":
        result = call(db, username, folder, "search", {"query": str(args.get("query") or "")[:200], "limit": 50})
        return json.dumps(result, ensure_ascii=False)[:MAX_TEXT], {"summary": str(args.get("query") or "")[:120]}
    if action == "write":
        call(db, username, folder, "write", {"path": path, "content": str(args.get("content") or "")})
        return f"Saved {path} on the person's computer.", {"summary": path}
    if action == "mkdir":
        call(db, username, folder, "mkdir", {"path": path})
        return f"Made the folder {path}.", {"summary": path}
    if action == "run":
        command = str(args.get("command") or "").strip()
        if not command:
            raise ComputerError("Give a command to run.")
        out = call(db, username, folder, "exec", {"command": command, "timeout": 240}) or {}
        text = (str(out.get("stdout") or "") + ("\n" + str(out.get("stderr")) if out.get("stderr") else "")).strip()
        text = (text[-MAX_TEXT:] or "(no output)") + f"\n[exit code {out.get('exit_code', 0)}]"
        return text, {"summary": command.splitlines()[0][:120], "command": command[:8000], "output": text[:8000]}
    raise ComputerError("Unknown action. Use folders, tree, read, search, write, mkdir or run.")
