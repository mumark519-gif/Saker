"""A cloud computer per project, on E2B.

Saker Code's agents and terminal need somewhere to run commands, tests and dev
servers that is isolated from this API host. When ``E2B_API_KEY`` is set, each
project gets its own E2B sandbox (a small Linux VM):

- the project's files are copied in before each command (only what changed);
- commands run there with a time limit, and the output comes back;
- the terminal panel is a real shell on that machine;
- an app the agent starts on a port gets a public preview link.

A sandbox shuts itself down after ``E2B_IDLE_SECONDS`` without use, so an idle
project costs nothing. The next command starts a fresh one.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shlex
import threading
import uuid
from pathlib import Path
from typing import Any, Callable

from app.config import get_settings
from app.db import SessionLocal
from app.services import environments
from app.services.files import project_root

logger = logging.getLogger(__name__)

PROJECT_DIR = "/home/user/project"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".saker"}
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES = 3000
OUTPUT_LIMIT = 20_000

_lock = threading.Lock()


class CloudBoxError(RuntimeError):
    """Something went wrong talking to the cloud computer; the message is safe to show."""


def enabled() -> bool:
    return bool(get_settings().e2b_api_key.strip())


def _sdk():
    import e2b

    return e2b


def _state_path() -> Path:
    root = Path(get_settings().workspace_root)
    root.mkdir(parents=True, exist_ok=True)
    return root / ".cloud_boxes.json"


def _load() -> dict[str, Any]:
    try:
        return json.loads(_state_path().read_text())
    except (OSError, ValueError):
        return {}


def _save(state: dict[str, Any]) -> None:
    path = _state_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, path)


def _open(project_id: uuid.UUID | str, *, create: bool = True):
    """Reconnect to the project's sandbox, or start a new one."""
    settings = get_settings()
    e2b = _sdk()
    key = str(project_id)
    with _lock:
        state = _load()
        entry = state.get(key)
        env = _environment(project_id)
        wanted = environments.fingerprint(env)
        if entry and entry.get("env") not in (None, wanted):
            # The project switched environment (or it changed): start a fresh computer that matches.
            try:
                e2b.Sandbox.kill(entry["sandbox_id"], api_key=settings.e2b_api_key)
            except Exception:  # noqa: BLE001 - already gone
                pass
            state.pop(key, None)
            _save(state)
            entry = None
        if entry:
            try:
                box = e2b.Sandbox.connect(entry["sandbox_id"], api_key=settings.e2b_api_key)
                box.set_timeout(settings.e2b_idle_seconds)
                return box, entry
            except Exception as exc:  # noqa: BLE001 - expired or gone: start fresh
                logger.info("cloud box %s for %s is gone (%s)", entry.get("sandbox_id"), key, type(exc).__name__)
                state.pop(key, None)
                _save(state)
        if not create:
            raise CloudBoxError("This project's cloud computer isn't running. Run a command to start it.")
        create_args = dict(
            template=settings.e2b_template or None, timeout=settings.e2b_idle_seconds,
            metadata={"saker_project": key, "saker_environment": str(env.get("id"))}, api_key=settings.e2b_api_key,
            envs=dict(env.get("env") or {}),
        )
        if env.get("network") == "off":
            create_args["allow_internet_access"] = False
        try:
            box = e2b.Sandbox.create(**create_args)
        except TypeError:  # an older SDK without these options
            create_args.pop("allow_internet_access", None)
            create_args.pop("envs", None)
            try:
                box = e2b.Sandbox.create(**create_args)
            except Exception as exc:  # noqa: BLE001
                logger.warning("cloud box start failed for %s: %s", key, type(exc).__name__)
                raise CloudBoxError("Couldn't start a cloud computer. Try again in a moment.") from exc
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud box start failed for %s: %s", key, type(exc).__name__)
            raise CloudBoxError("Couldn't start a cloud computer. Try again in a moment.") from exc
        entry = {"sandbox_id": box.sandbox_id, "synced": {}, "env": wanted, "setup_pending": bool((env.get("setup") or "").strip())}
        state[key] = entry
        _save(state)
        return box, entry


def _environment(project_id) -> dict:
    try:
        with SessionLocal() as db:
            return environments.for_project(db, project_id)
    except Exception:  # noqa: BLE001 - fall back to the default computer
        return environments.DEFAULT


def setup_once(project_id, box, entry: dict) -> str | None:
    """Run the environment's setup script the first time the computer is used. Returns its output on failure."""
    if not entry.get("setup_pending"):
        return None
    script = (_environment(project_id).get("setup") or "").strip()
    entry["setup_pending"] = False
    with _lock:
        state = _load()
        if str(project_id) in state:
            state[str(project_id)]["setup_pending"] = False
            _save(state)
    if not script:
        return None
    try:
        box.commands.run(f"mkdir -p {PROJECT_DIR}", timeout=30)
        result = box.commands.run(f"bash -lc {shlex.quote(script)}", cwd=PROJECT_DIR, timeout=600)
        if getattr(result, "exit_code", 0):
            return (getattr(result, "stderr", "") or getattr(result, "stdout", ""))[-2000:]
    except Exception as exc:  # noqa: BLE001 - a non-zero exit raises in the SDK
        detail = (getattr(exc, "stderr", "") or getattr(exc, "stdout", "") or type(exc).__name__)
        return f"The environment's setup script failed:\n{str(detail)[-2000:]}"
    return None


def _local_files(project_id: uuid.UUID | str) -> dict[str, Path]:
    root = project_root(uuid.UUID(str(project_id)))
    out: dict[str, Path] = {}
    if not root.exists():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".cache")]
        for name in filenames:
            path = Path(dirpath) / name
            try:
                if path.is_symlink() or path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            out[path.relative_to(root).as_posix()] = path
            if len(out) >= MAX_FILES:
                return out
    return out


def _digest(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def sync(project_id: uuid.UUID | str, box, entry: dict) -> int:
    """Copy new and changed project files into the sandbox; remove deleted ones. Returns files sent."""
    files = _local_files(project_id)
    synced: dict[str, str] = dict(entry.get("synced") or {})
    sent = 0
    for rel, path in files.items():
        digest = _digest(path)
        if synced.get(rel) == digest:
            continue
        box.files.write(f"{PROJECT_DIR}/{rel}", path.read_bytes())
        synced[rel] = digest
        sent += 1
    for rel in [r for r in synced if r not in files]:
        try:
            box.files.remove(f"{PROJECT_DIR}/{rel}")
        except Exception:  # noqa: BLE001 - already gone is fine
            pass
        synced.pop(rel, None)
    if not files:
        box.commands.run(f"mkdir -p {PROJECT_DIR}", timeout=30)
    entry["synced"] = synced
    with _lock:
        state = _load()
        if str(project_id) in state:
            state[str(project_id)]["synced"] = synced
            _save(state)
    return sent


def run(project_id: uuid.UUID | str, command: str, *, timeout: int | None = None) -> dict[str, Any]:
    """Run one shell command in the project's cloud computer."""
    settings = get_settings()
    box, entry = _open(project_id)
    sync(project_id, box, entry)
    setup_error = setup_once(project_id, box, entry)
    e2b = _sdk()
    if setup_error:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": setup_error, "sandbox_id": box.sandbox_id}
    try:
        result = box.commands.run(command, cwd=PROJECT_DIR, timeout=timeout or settings.cloud_command_timeout)
        stdout, stderr, code = result.stdout, result.stderr, result.exit_code
    except e2b.CommandExitException as exc:
        stdout, stderr, code = exc.stdout, exc.stderr, exc.exit_code
    except e2b.TimeoutException:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": "The command took too long and was stopped.",
                "timed_out": True, "sandbox_id": box.sandbox_id}
    return {"ok": code == 0, "exit_code": code, "stdout": (stdout or "")[-OUTPUT_LIMIT:],
            "stderr": (stderr or "")[-OUTPUT_LIMIT:], "sandbox_id": box.sandbox_id}


def preview_url(project_id: uuid.UUID | str, port: int) -> str:
    """A public link to an app listening on ``port`` inside the project's cloud computer."""
    if not 1 <= int(port) <= 65535:
        raise CloudBoxError("Pick a port between 1 and 65535.")
    box, _ = _open(project_id, create=False)
    return f"https://{box.get_host(int(port))}"


def status(project_id: uuid.UUID | str) -> dict[str, Any]:
    entry = _load().get(str(project_id))
    return {"enabled": enabled(), "running": bool(entry), "sandbox_id": (entry or {}).get("sandbox_id"),
            "idle_seconds": get_settings().e2b_idle_seconds}


def stop(project_id: uuid.UUID | str) -> bool:
    with _lock:
        state = _load()
        entry = state.pop(str(project_id), None)
        _save(state)
    if not entry:
        return False
    try:
        _sdk().Sandbox.kill(entry["sandbox_id"], api_key=get_settings().e2b_api_key)
    except Exception:  # noqa: BLE001 - already stopped is fine
        pass
    return True


class Terminal:
    """An interactive shell on the project's cloud computer."""

    def __init__(self, project_id: uuid.UUID | str, *, cols: int, rows: int, on_data: Callable[[bytes], None]):
        e2b = _sdk()
        self.box, entry = _open(project_id)
        sync(project_id, self.box, entry)
        setup_once(project_id, self.box, entry)
        self.handle = self.box.pty.create(e2b.PtySize(rows=rows, cols=cols), cwd=PROJECT_DIR, timeout=0)
        self.pid = self.handle.pid
        self.alive = True

        def pump() -> None:
            try:
                self.handle.wait(on_pty=on_data)
            except Exception:  # noqa: BLE001 - the shell exited or the box stopped
                pass
            finally:
                self.alive = False

        threading.Thread(target=pump, daemon=True, name=f"cloud-pty-{self.pid}").start()

    def write(self, data: bytes) -> None:
        self.box.pty.send_stdin(self.pid, data)

    def resize(self, cols: int, rows: int) -> None:
        self.box.pty.resize(self.pid, _sdk().PtySize(rows=rows, cols=cols))

    def close(self) -> None:
        self.alive = False
        try:
            self.box.pty.kill(self.pid)
        except Exception:  # noqa: BLE001
            pass
