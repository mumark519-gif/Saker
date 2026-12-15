"""Persistent interactive shell sessions — ConPTY/PTY when available, Docker exec for fleet sandboxes."""

from __future__ import annotations

import base64
import contextlib
import logging
import os
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from app.config import get_settings
from app.services.files import project_root
from app.services.sandbox import docker_available

logger = logging.getLogger(__name__)

OutputCb = Callable[[bytes], None]


@dataclass
class PtySession:
    id: str
    user_id: str
    project_id: str
    mode: str  # local_conpty | local_pipe | docker_exec
    cols: int = 80
    rows: int = 24
    cwd: str = ""
    alive: bool = True
    _proc: Any = field(default=None, repr=False)
    _pty: Any = field(default=None, repr=False)
    _readers: list[OutputCb] = field(default_factory=list, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _container: str | None = None
    # Recent output, replayed to a client that connects (or reconnects) later,
    # so the first prompt isn't lost.
    _scrollback: bytearray = field(default_factory=bytearray, repr=False)
    # When the last viewer left (closing the panel or the page). The shell keeps running; it's closed after
    # DETACHED_TTL with nobody watching, or when the person closes its tab.
    detached_at: float | None = None


SCROLLBACK_BYTES = 64 * 1024
DETACHED_TTL = 30 * 60

_sessions: dict[str, PtySession] = {}
_sessions_lock = threading.Lock()


def get_session(session_id: str) -> PtySession | None:
    with _sessions_lock:
        return _sessions.get(session_id)


def reap_detached(now: float | None = None) -> int:
    """Close shells nobody has watched for DETACHED_TTL, and drop dead ones."""
    import time

    now = time.time() if now is None else now
    with _sessions_lock:
        stale = [s.id for s in _sessions.values()
                 if not s.alive or (s.detached_at is not None and now - s.detached_at > DETACHED_TTL)]
    for sid in stale:
        close_session(sid)
    return len(stale)


def list_sessions(user_id: str) -> list[dict[str, Any]]:
    reap_detached()
    with _sessions_lock:
        return [
            {
                "id": s.id,
                "project_id": s.project_id,
                "mode": s.mode,
                "alive": s.alive,
                "cols": s.cols,
                "rows": s.rows,
                "cwd": s.cwd,
            }
            for s in _sessions.values()
            if s.user_id == user_id
        ]


def _start_reader(session: PtySession) -> None:
    def loop() -> None:
        try:
            while session.alive:
                data = b""
                if session.mode == "local_conpty" and session._pty is not None:
                    try:
                        data = session._pty.read(4096)
                    except Exception:  # noqa: BLE001
                        break
                elif session._proc and session._proc.stdout:
                    data = session._proc.stdout.read(4096)
                    if not data:
                        break
                else:
                    break
                if data:
                    chunk = data if isinstance(data, bytes) else data.encode("utf-8", errors="replace")
                    with session._lock:
                        session._scrollback.extend(chunk)
                        if len(session._scrollback) > SCROLLBACK_BYTES:
                            del session._scrollback[: len(session._scrollback) - SCROLLBACK_BYTES]
                        cbs = list(session._readers)
                    for cb in cbs:
                        try:
                            cb(data if isinstance(data, bytes) else data.encode("utf-8", errors="replace"))
                        except Exception:  # noqa: BLE001
                            pass
                else:
                    time.sleep(0.02)
        finally:
            session.alive = False

    threading.Thread(target=loop, daemon=True, name=f"pty-read-{session.id}").start()


def create_session(
    *,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
    cols: int = 80,
    rows: int = 24,
    shell: str | None = None,
    sandbox_container: str | None = None,
) -> PtySession:
    settings = get_settings()
    from app.services import bridge, cloud_box

    if bridge.is_local(project_id) and not sandbox_container:
        # A folder on the person's own computer (Saker Connect): the terminal opens there.
        return _computer_session(user_id=user_id, project_id=project_id, cols=cols, rows=rows)
    if cloud_box.enabled() and not sandbox_container:
        return _cloud_session(user_id=user_id, project_id=project_id, cols=cols, rows=rows)
    if not (sandbox_container and docker_available()) and not settings.host_shell_allowed:
        # Never hand out a shell on the API host: it holds every secret and every user's files.
        raise PermissionError("The terminal runs on a cloud computer, and none is set up on this server yet.")
    cwd = str(project_root(project_id))
    os.makedirs(cwd, exist_ok=True)
    sid = uuid.uuid4().hex[:12]
    session = PtySession(
        id=sid,
        user_id=str(user_id),
        project_id=str(project_id),
        mode="local_pipe",
        cols=cols,
        rows=rows,
        cwd=cwd,
    )

    # Prefer Docker interactive exec when a fleet container is provided
    if sandbox_container and docker_available():
        session.mode = "docker_exec"
        session._container = sandbox_container
        cmd = [
            "docker",
            "exec",
            "-i",
            sandbox_container,
            "sh",
            "-lc",
            f"cd /workspace && exec {shell or 'sh'}",
        ]
        session._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )
        _start_reader(session)
        with _sessions_lock:
            _sessions[sid] = session
        return session

    # Windows ConPTY via pywinpty when installed
    if os.name == "nt":
        try:
            from winpty import PtyProcess  # type: ignore

            exe = shell or os.environ.get("COMSPEC") or "powershell.exe"
            session._pty = PtyProcess.spawn(exe, cwd=cwd, dimensions=(rows, cols))
            session.mode = "local_conpty"
            _start_reader(session)
            with _sessions_lock:
                _sessions[sid] = session
            return session
        except Exception as exc:  # noqa: BLE001
            logger.info("ConPTY unavailable (%s); trying pipe shell", exc)

    # POSIX PTY
    if os.name != "nt":
        try:
            import pty as posix_pty

            master, slave = posix_pty.openpty()
            exe = shell or os.environ.get("SHELL") or "/bin/bash"
            session._proc = subprocess.Popen(
                [exe],
                cwd=cwd,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                close_fds=True,
                start_new_session=True,
            )
            os.close(slave)

            class _Master:
                def __init__(self, fd: int):
                    self.fd = fd

                def read(self, n: int) -> bytes:
                    return os.read(self.fd, n)

                def write(self, data: bytes) -> None:
                    os.write(self.fd, data)

                def setwinsize(self, r: int, c: int) -> None:
                    import fcntl
                    import struct
                    import termios

                    winsize = struct.pack("HHHH", r, c, 0, 0)
                    fcntl.ioctl(self.fd, termios.TIOCSWINSZ, winsize)

            session._pty = _Master(master)
            session.mode = "local_conpty"
            _start_reader(session)
            with _sessions_lock:
                _sessions[sid] = session
            return session
        except Exception as exc:  # noqa: BLE001
            logger.info("POSIX PTY unavailable (%s)", exc)

    # Piped shell fallback — real process I/O, not a fabricated terminal
    if os.name == "nt":
        exe = shell or "powershell.exe"
        args = [exe, "-NoLogo", "-NoExit"] if "powershell" in exe.lower() else [exe]
    else:
        exe = shell or os.environ.get("SHELL") or "/bin/bash"
        args = [exe]
    session._proc = subprocess.Popen(
        args,
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
        text=False,
    )
    session.mode = "local_pipe"
    _start_reader(session)
    with _sessions_lock:
        _sessions[sid] = session
    return session


def _emit(session: PtySession, chunk: bytes) -> None:
    with session._lock:
        session._scrollback.extend(chunk)
        if len(session._scrollback) > SCROLLBACK_BYTES:
            del session._scrollback[: len(session._scrollback) - SCROLLBACK_BYTES]
        cbs = list(session._readers)
    for cb in cbs:
        try:
            cb(chunk)
        except Exception:  # noqa: BLE001
            pass


def _computer_call(session: PtySession, op: str, args: dict, timeout: float = 15) -> Any:
    from fastapi import HTTPException

    from app.services import bridge

    try:
        return bridge.call(uuid.UUID(session.project_id), op, args, timeout=timeout)
    except HTTPException as exc:
        if exc.status_code == 400 and "Unknown request" in str(exc.detail):
            raise RuntimeError("Update Saker Connect on your computer to use the terminal there (download it again from Saker).") from exc
        raise RuntimeError(str(exc.detail)) from exc


def _computer_session(*, user_id: uuid.UUID, project_id: uuid.UUID, cols: int, rows: int) -> PtySession:
    """A shell on the person's own computer, in the connected folder, through Saker Connect."""
    session = PtySession(id=uuid.uuid4().hex[:12], user_id=str(user_id), project_id=str(project_id),
                         mode="computer", cols=cols, rows=rows, cwd="")
    opened = _computer_call(session, "term_open", {"cols": cols, "rows": rows})
    session._pty = str((opened or {}).get("id") or "")

    def loop() -> None:
        since, failures = 0, 0
        while session.alive:
            try:
                out = _computer_call(session, "term_read", {"id": session._pty, "since": since, "wait": 8}, timeout=20)
                failures = 0
            except RuntimeError as exc:
                failures += 1
                if failures >= 3 or "closed" in str(exc):
                    _emit(session, f"\r\n[{exc}]\r\n".encode())
                    session.alive = False
                    break
                time.sleep(1)
                continue
            data = base64.b64decode(out.get("data") or "")
            if data:
                _emit(session, data)
            since = int(out.get("next") or since)
            if not out.get("alive", True):
                _emit(session, b"\r\n[The terminal closed.]\r\n")
                session.alive = False

    threading.Thread(target=loop, daemon=True, name=f"pty-computer-{session.id}").start()
    with _sessions_lock:
        _sessions[session.id] = session
    return session


def _cloud_session(*, user_id: uuid.UUID, project_id: uuid.UUID, cols: int, rows: int) -> PtySession:
    """A shell on the project's cloud computer (see cloud_box)."""
    from app.services import cloud_box

    session = PtySession(id=uuid.uuid4().hex[:12], user_id=str(user_id), project_id=str(project_id),
                         mode="cloud", cols=cols, rows=rows, cwd=cloud_box.PROJECT_DIR)

    def on_data(data: bytes) -> None:
        chunk = data if isinstance(data, bytes) else str(data).encode("utf-8", errors="replace")
        with session._lock:
            session._scrollback.extend(chunk)
            if len(session._scrollback) > SCROLLBACK_BYTES:
                del session._scrollback[: len(session._scrollback) - SCROLLBACK_BYTES]
            cbs = list(session._readers)
        for cb in cbs:
            try:
                cb(chunk)
            except Exception:  # noqa: BLE001
                pass

    try:
        session._pty = cloud_box.Terminal(project_id, cols=cols, rows=rows, on_data=on_data)
    except cloud_box.CloudBoxError as exc:
        raise RuntimeError(str(exc)) from exc
    with _sessions_lock:
        _sessions[session.id] = session
    return session


def write_stdin(session_id: str, data: bytes) -> None:
    session = get_session(session_id)
    if not session or not session.alive:
        raise RuntimeError("session dead")
    if session.mode == "computer":
        _computer_call(session, "term_write", {"id": session._pty, "data": base64.b64encode(
            data if isinstance(data, bytes) else data.encode("utf-8")).decode()})
        return
    if session.mode == "cloud":
        if not session._pty.alive:
            session.alive = False
            raise RuntimeError("session dead")
        session._pty.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return
    if session.mode == "local_conpty" and session._pty is not None:
        raw = data if isinstance(data, bytes) else data.encode("utf-8")
        # POSIX pseudo-terminals take bytes; Windows ConPTY (pywinpty) takes text.
        session._pty.write(raw if hasattr(session._pty, "fd") else raw.decode("utf-8", errors="replace"))
        return
    if session._proc and session._proc.stdin:
        session._proc.stdin.write(data)
        session._proc.stdin.flush()
        return
    raise RuntimeError("no stdin")


def resize(session_id: str, cols: int, rows: int) -> None:
    session = get_session(session_id)
    if not session:
        raise KeyError("session not found")
    session.cols = cols
    session.rows = rows
    if session.mode == "computer":
        return
    if session.mode == "cloud":
        session._pty.resize(cols, rows)
        return
    if session.mode == "local_conpty" and session._pty is not None:
        if hasattr(session._pty, "setwinsize"):
            session._pty.setwinsize(rows, cols)
        elif hasattr(session._pty, "set_size"):
            session._pty.set_size(rows, cols)


def subscribe(session_id: str, cb: OutputCb) -> None:
    session = get_session(session_id)
    if not session:
        raise KeyError("session not found")
    with session._lock:
        backlog = bytes(session._scrollback)
        session._readers.append(cb)
        session.detached_at = None
    if backlog:
        cb(backlog)


def unsubscribe(session_id: str, cb: OutputCb) -> None:
    """A viewer left. The shell keeps running so it can be opened again with its output."""
    import time

    session = get_session(session_id)
    if not session:
        return
    with session._lock:
        if cb in session._readers:
            session._readers.remove(cb)
        if not session._readers:
            session.detached_at = time.time()


def close_session(session_id: str) -> None:
    session = get_session(session_id)
    if not session:
        return
    session.alive = False
    if session.mode == "computer":
        with contextlib.suppress(Exception):
            _computer_call(session, "term_close", {"id": session._pty})
    elif session.mode == "cloud" and session._pty is not None:
        session._pty.close()
    try:
        if session._proc:
            session._proc.terminate()
    except Exception:  # noqa: BLE001
        pass
    with _sessions_lock:
        _sessions.pop(session_id, None)
