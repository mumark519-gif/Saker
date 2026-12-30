"""Background jobs on the person's own computer (Saker Connect, or a folder linked in the desktop app).

The same three calls as on the cloud computer (``cloud_box.start_background`` / ``check_job`` / ``stop_job``), so
the agent works the same way wherever the project lives: start a dev server or watcher, hear within a few seconds
whether it's serving, crashed or still starting, then check on it or stop it. The computer keeps each job's
output in memory (never in the person's folder) and stops every job when the folder is disconnected.

Computer side: ``job_start`` / ``job_check`` / ``job_stop`` / ``job_list`` in ``saker-connect.mjs`` and the
desktop app's ``jobs.rs``.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import HTTPException

from app.services import bridge
from app.services.cloud_box import _JOB_ID, START_WAIT_SECONDS, _describe, _ports_in

# What an older Saker Connect or desktop app says to an operation it doesn't know.
_UNKNOWN = "Unknown request"
OUTDATED = ("Keeping a command running on your computer needs the latest Saker Connect: download it again from "
            "Connect your computer in Saker (or update the Saker app) and reconnect the folder.")


class LocalJobError(Exception):
    """A plain-words reason the job couldn't be started or reached."""


def _call(project_id: uuid.UUID | str, op: str, args: dict[str, Any], *, timeout: float = 30) -> Any:
    try:
        return bridge.call(uuid.UUID(str(project_id)), op, args, timeout=timeout)
    except HTTPException as exc:
        detail = str(exc.detail)
        if exc.status_code == 400 and detail == _UNKNOWN:
            raise LocalJobError(OUTDATED) from exc
        raise LocalJobError(detail) from exc


def _probe(raw: dict[str, Any] | None, offset: int) -> dict[str, Any]:
    """The computer's answer in the shape ``cloud_box._describe`` reads."""
    raw = raw or {}
    state = str(raw.get("state") or "unknown")
    if state not in {"running", "exited", "missing"}:
        state = "unknown"
    exit_code = raw.get("exit_code")
    return {"state": state, "exit_code": int(exit_code) if isinstance(exit_code, int) else None,
            "size": int(raw.get("size") or offset), "output": str(raw.get("output") or "")}


def start(project_id: uuid.UUID | str, command: str, *, wait_seconds: float | None = None) -> dict[str, Any]:
    """Start ``command`` in the background on the person's computer and say how it's doing a few seconds later."""
    started = _call(project_id, "job_start", {"command": command})
    job_id = str((started or {}).get("job_id") or "")
    if not _JOB_ID.match(job_id):
        raise LocalJobError("Your computer didn't start the command. Try again in a moment.")

    wait = START_WAIT_SECONDS if wait_seconds is None else max(0.0, wait_seconds)
    deadline = time.monotonic() + wait
    seen = ""
    probe: dict[str, Any] = {"state": "unknown", "size": 0, "output": ""}
    pause = 0.25
    try:
        probe = _probe(_call(project_id, "job_check", {"job_id": job_id, "since": 0}), 0)
        seen += probe["output"]
        while time.monotonic() < deadline:
            if probe["state"] in {"exited", "missing"} or _ports_in(seen):
                break
            remaining = max(0.0, deadline - time.monotonic())
            asked = time.monotonic()
            # The computer answers as soon as there's new output (or after `wait`), so this rarely spins.
            nxt = _probe(_call(project_id, "job_check", {"job_id": job_id, "since": probe["size"],
                                                        "wait": round(min(remaining, 3.0), 2)}), probe["size"])
            seen += nxt["output"]
            probe = {**nxt, "output": seen}
            if not nxt["output"] and time.monotonic() - asked < 0.2:  # an app that ignores `wait`
                time.sleep(min(pause, remaining))
                pause = min(pause * 1.6, 1.5)
    except LocalJobError:
        # It started; the computer just didn't answer the check. Say so instead of losing the job id.
        probe = {**probe, "state": "unknown"}
    probe["output"] = seen
    return _describe(job_id, command, probe, starting=True, on_computer=True)


def check(project_id: uuid.UUID | str, job_id: str | None = None, *, since: int | None = None) -> dict[str, Any]:
    """How a job is doing and its newest output. Without ``job_id``, lists the jobs on the computer."""
    job_id = (job_id or "").strip() or None
    if job_id and not _JOB_ID.match(job_id):
        return {"ok": False, "error": "That isn't a job id. Job ids look like 3f9a1c2b; call check_job without one to list them."}
    try:
        if not job_id:
            listed = []
            for item in _call(project_id, "job_list", {}) or []:
                jid = str(item.get("job_id") or "")
                if not _JOB_ID.match(jid):
                    continue
                raw = _call(project_id, "job_check", {"job_id": jid, "since": 0})
                info = _describe(jid, str(item.get("command") or ""), _probe(raw, 0), on_computer=True)
                listed.append({k: info.get(k) for k in ("job_id", "command", "status", "running", "exit_code", "port", "url")})
            if not listed:
                return {"ok": True, "jobs": [], "message": "No background jobs on the person's computer yet."}
            running = sum(1 for j in listed if j["running"])
            return {"ok": True, "jobs": listed, "message": f"{len(listed)} background job(s), {running} running."}
        offset = max(0, int(since or 0))
        raw = _call(project_id, "job_check", {"job_id": job_id, "since": offset})
    except LocalJobError as exc:
        return {"ok": False, "error": str(exc)}
    probe = _probe(raw, offset)
    info = _describe(job_id, str((raw or {}).get("command") or ""), probe, on_computer=True)
    info["ok"] = probe["state"] != "missing"
    info["next_since"] = probe["size"]
    if probe["state"] == "missing":
        info["error"] = info["message"]
    return info


def stop(project_id: uuid.UUID | str, job_id: str) -> dict[str, Any]:
    """Stop a job and everything it started on the person's computer."""
    job_id = (job_id or "").strip()
    if not _JOB_ID.match(job_id):
        return {"ok": False, "error": "That isn't a job id. Call check_job without one to list the jobs."}
    try:
        raw = _call(project_id, "job_stop", {"job_id": job_id}) or {}
    except LocalJobError as exc:
        return {"ok": False, "error": str(exc)}
    word = str(raw.get("result") or "")
    if word == "missing":
        return {"ok": False, "error": f"There's no job {job_id} on the person's computer."}
    if word == "already":
        return {"ok": True, "stopped": False, "running": False, "exit_code": raw.get("exit_code"),
                "message": f"Job {job_id} had already ended (exit code {raw.get('exit_code')})."}
    return {"ok": True, "stopped": True, "running": False, "job_id": job_id,
            "message": f"Stopped job {job_id} and everything it started"
                       + (" (it had to be forced)." if word == "killed" else ".")}
