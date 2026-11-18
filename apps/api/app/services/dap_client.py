"""Debug Adapter Protocol client — launches debugpy / node inspect adapters."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.services.files import project_root

logger = logging.getLogger(__name__)
EventCb = Callable[[dict[str, Any]], None]


@dataclass
class DapSession:
    id: str
    user_id: str
    project_id: str
    adapter: str
    alive: bool = True
    _proc: subprocess.Popen[str] | None = None
    _next_id: int = 1
    _seq_lock: threading.Lock = field(default_factory=threading.Lock)
    _listeners: list[EventCb] = field(default_factory=list)
    _break_points: dict[str, list[int]] = field(default_factory=dict)

    def send(self, command: str, arguments: dict[str, Any] | None = None) -> int:
        with self._seq_lock:
            seq = self._next_id
            self._next_id += 1
        body = {"seq": seq, "type": "request", "command": command, "arguments": arguments or {}}
        self._write(body)
        return seq

    def _write(self, payload: dict[str, Any]) -> None:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("DAP process dead")
        raw = json.dumps(payload)
        self._proc.stdin.write(f"Content-Length: {len(raw.encode('utf-8'))}\r\n\r\n{raw}")
        self._proc.stdin.flush()


_sessions: dict[str, DapSession] = {}
_lock = threading.Lock()


def get_session(session_id: str) -> DapSession | None:
    with _lock:
        return _sessions.get(session_id)


def available_adapters() -> dict[str, bool]:
    """Honest availability: python only if debugpy import works; node until adapter ships."""
    python_ok = False
    py = shutil.which("python") or shutil.which("python3")
    if py:
        check = subprocess.run([py, "-c", "import debugpy"], capture_output=True, text=True, check=False)
        python_ok = check.returncode == 0
    return {
        "python": python_ok,
        "node": False,  # DAP JS adapter not bundled — fail closed
    }


def _read_loop(session: DapSession) -> None:
    proc = session._proc
    if not proc or not proc.stdout:
        return
    while session.alive:
        header = proc.stdout.readline()
        if not header:
            if proc.poll() is not None:
                break
            continue
        if not header.lower().startswith("content-length:"):
            continue
        try:
            length = int(header.split(":", 1)[1].strip())
        except ValueError:
            continue
        while True:
            blank = proc.stdout.readline()
            if blank in ("\n", "\r\n", ""):
                break
        body = proc.stdout.read(length)
        try:
            msg = json.loads(body)
        except json.JSONDecodeError:
            continue
        for cb in list(session._listeners):
            try:
                cb(msg)
            except Exception:  # noqa: BLE001
                pass
    session.alive = False


def start_session(
    *,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
    adapter: str,
    program: str,
    args: list[str] | None = None,
) -> DapSession:
    root = project_root(project_id)
    program_path = (root / program).resolve()
    if not str(program_path).startswith(str(root.resolve())):
        raise RuntimeError("program path escapes workspace")
    if not program_path.is_file():
        raise FileNotFoundError(f"Program not found: {program}")

    if adapter == "python":
        py = shutil.which("python") or shutil.which("python3")
        if not py:
            raise RuntimeError("python not on PATH")
        # debugpy adapter mode
        cmd = [py, "-m", "debugpy.adapter"]
    elif adapter == "node":
        node = shutil.which("node")
        if not node:
            raise RuntimeError("node not on PATH")
        # Use node --inspect-brk via a minimal custom launcher that speaks DAP is heavy;
        # require vscode-js-debug style adapter or fail honestly.
        raise RuntimeError(
            "Node DAP adapter binary not bundled. Install a DAP-compatible JS debug adapter or use Python debugpy."
        )
    else:
        raise RuntimeError(f"Unsupported adapter: {adapter}")

    # Ensure debugpy present
    if adapter == "python":
        check = subprocess.run(
            [cmd[0], "-c", "import debugpy"],
            capture_output=True,
            text=True,
            check=False,
        )
        if check.returncode != 0:
            raise RuntimeError("debugpy not installed. Run: pip install debugpy")

    sid = uuid.uuid4().hex[:12]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(root),
        bufsize=0,
    )
    session = DapSession(id=sid, user_id=str(user_id), project_id=str(project_id), adapter=adapter, _proc=proc)
    with _lock:
        _sessions[sid] = session
    threading.Thread(target=_read_loop, args=(session,), daemon=True, name=f"dap-{sid}").start()
    session.send(
        "initialize",
        {
            "clientID": "kernel-ai",
            "clientName": "Kernel AI",
            "adapterID": adapter,
            "pathFormat": "path",
            "linesStartAt1": True,
            "columnsStartAt1": True,
            "supportsVariableType": True,
        },
    )
    session.send(
        "launch",
        {
            "name": "Kernel Launch",
            "type": adapter,
            "request": "launch",
            "program": str(program_path),
            "cwd": str(root),
            "args": args or [],
            "console": "internalConsole",
        },
    )
    return session


def set_breakpoints(session_id: str, path: str, lines: list[int]) -> None:
    session = get_session(session_id)
    if not session:
        raise KeyError("session not found")
    session._break_points[path] = lines
    root = project_root(uuid.UUID(session.project_id))
    source = {"path": str((root / path).resolve())}
    session.send(
        "setBreakpoints",
        {"source": source, "breakpoints": [{"line": ln} for ln in lines]},
    )


def subscribe(session_id: str, cb: EventCb) -> None:
    session = get_session(session_id)
    if not session:
        raise KeyError("session not found")
    session._listeners.append(cb)


def send_command(session_id: str, command: str, arguments: dict[str, Any] | None = None) -> int:
    session = get_session(session_id)
    if not session:
        raise KeyError("session not found")
    return session.send(command, arguments)


def close_session(session_id: str) -> None:
    session = get_session(session_id)
    if not session:
        return
    session.alive = False
    try:
        session.send("disconnect", {"terminateDebuggee": True})
    except Exception:  # noqa: BLE001
        pass
    if session._proc:
        try:
            session._proc.terminate()
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        _sessions.pop(session_id, None)
