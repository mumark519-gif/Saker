"""Run Python for Saker's agent on a cloud computer (E2B), one per task.

The agent writes code to analyze data, make charts or build files (spreadsheets,
documents, PDFs). It runs in an isolated E2B sandbox, never on this server.
Files the code saves in ``/home/user/output`` come back as downloads on the task.
The sandbox is shut down when the task ends, and it stops by itself when idle.
"""
from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from app.core.settings import settings

log = logging.getLogger(__name__)

WORK_DIR = "/home/user"
OUTPUT_DIR = f"{WORK_DIR}/output"
IDLE_SECONDS = 600
RUN_TIMEOUT = 180
SETUP = ("pip install --quiet --disable-pip-version-check pandas numpy matplotlib openpyxl python-docx "
         "reportlab python-pptx 2>&1 | tail -2")
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_FILES_PER_RUN = 10
OUTPUT_LIMIT = 12_000


class CodeRunError(RuntimeError):
    """A problem running code; the message is safe to show and to give the model."""


def _key() -> str:
    return (settings.e2b_api_key or "").strip()


def enabled() -> bool:
    return bool(_key())


def _sdk():
    import e2b

    return e2b


def _box(agent: dict):
    """Reconnect to this task's sandbox, or start one and install the data libraries."""
    e2b = _sdk()
    sandbox_id = agent.get("sandbox_id")
    if sandbox_id:
        try:
            box = e2b.Sandbox.connect(sandbox_id, api_key=_key())
            box.set_timeout(IDLE_SECONDS)
            return box
        except Exception:  # noqa: BLE001 - expired: start a new one
            agent.pop("sandbox_id", None)
    try:
        box = e2b.Sandbox.create(timeout=IDLE_SECONDS, api_key=_key(), metadata={"saker": "work"})
    except Exception as exc:  # noqa: BLE001
        raise CodeRunError("Couldn't start a cloud computer to run code. Try again in a moment.") from exc
    agent["sandbox_id"] = box.sandbox_id
    box.commands.run(f"mkdir -p {OUTPUT_DIR} && {SETUP}", timeout=240)
    return box


def run_python(agent: dict, username: str, code: str) -> tuple[str, list[dict[str, Any]]]:
    """Run ``code``; return what it printed and the files it saved (stored for download)."""
    from app.services.artifact_storage import artifact_metadata, user_artifact_root

    e2b = _sdk()
    box = _box(agent)
    before = {entry.path for entry in box.files.list(OUTPUT_DIR)}
    script = f"{WORK_DIR}/step_{uuid.uuid4().hex[:8]}.py"
    box.files.write(script, code)
    try:
        result = box.commands.run(f"cd {WORK_DIR} && python3 {script}", timeout=RUN_TIMEOUT)
        stdout, stderr, code_ = result.stdout, result.stderr, result.exit_code
    except e2b.CommandExitException as exc:
        stdout, stderr, code_ = exc.stdout, exc.stderr, exc.exit_code
    except e2b.TimeoutException as exc:
        raise CodeRunError(f"The code ran longer than {RUN_TIMEOUT} seconds and was stopped.") from exc
    files = []
    for entry in box.files.list(OUTPUT_DIR):
        if entry.path in before or str(getattr(entry, "type", "file")).lower().endswith("dir"):
            continue
        if len(files) >= MAX_FILES_PER_RUN:
            break
        data = box.files.read(entry.path, format="bytes")
        if len(data) > MAX_FILE_BYTES:
            continue
        name = Path(entry.path).name
        suffix = Path(name).suffix.lower()[:10]
        stored = user_artifact_root(username) / f"{uuid.uuid4().hex}{suffix}"
        stored.write_bytes(bytes(data))
        meta = artifact_metadata(stored)
        files.append({"id": meta["artifact_id"], "title": name, "kind": meta["type"], "url": meta["download"],
                      "size": len(data)})
    out = (stdout or "")[-OUTPUT_LIMIT:]
    if stderr:
        out += f"\n[stderr]\n{(stderr or '')[-OUTPUT_LIMIT:]}"
    if code_:
        out += f"\n[exit code {code_}]"
    return out.strip() or "(no output)", files


def stop(agent: dict) -> None:
    sandbox_id = agent.pop("sandbox_id", None)
    if not sandbox_id or not enabled():
        return
    try:
        _sdk().Sandbox.kill(sandbox_id, api_key=_key())
    except Exception:  # noqa: BLE001 - already gone is fine
        pass
