"""Language server process lifecycle + JSON-RPC stdio bridge."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.services.files import project_root

logger = logging.getLogger(__name__)

MessageCb = Callable[[dict[str, Any]], None]

SERVERS: dict[str, list[str]] = {
    "python": ["pyright-langserver", "--stdio"],
    "typescript": ["typescript-language-server", "--stdio"],
    "javascript": ["typescript-language-server", "--stdio"],
    "typescriptreact": ["typescript-language-server", "--stdio"],
    "javascriptreact": ["typescript-language-server", "--stdio"],
}


def language_for_path(path: str) -> str | None:
    ext = Path(path).suffix.lower()
    return {
        ".py": "python",
        ".ts": "typescript",
        ".tsx": "typescriptreact",
        ".js": "javascript",
        ".jsx": "javascriptreact",
        ".rs": "rust",
        ".go": "go",
    }.get(ext)


def _extension_server_cmds() -> dict[str, list[str]]:
    """Merge LSP packs contributed by installed Saker extensions (any user aggregate)."""
    out: dict[str, list[str]] = {}
    try:
        from app.services import extension_host as host

        catalog = host.list_catalog()
        for item in catalog:
            for pack in (item.get("contributes") or {}).get("lsp") or []:
                lang = str(pack.get("languageId") or "")
                command = pack.get("command")
                if lang and isinstance(command, list) and command:
                    out[lang] = [str(c) for c in command]
    except Exception as exc:  # noqa: BLE001
        logger.debug("extension lsp packs unavailable: %s", exc)
    return out


def resolve_server_cmd(language_id: str) -> list[str] | None:
    from app.config import get_settings

    # These servers run code from the project (its own TypeScript and plugins, build scripts, macros), so where this
    # host isn't the person's own machine only Python's, which reads the code without running it, is offered.
    if language_id != "python" and not get_settings().host_shell_allowed:
        return None
    if language_id == "rust" and shutil.which("rust-analyzer"):
        return ["rust-analyzer"]
    cmd = SERVERS.get(language_id) or _extension_server_cmds().get(language_id)
    if not cmd:
        return None
    if shutil.which(cmd[0]):
        return cmd
    if cmd[0] in {"typescript-language-server", "pyright-langserver"} and shutil.which("npx"):
        return ["npx", "--yes", cmd[0], *cmd[1:]]
    return None


@dataclass
class LspSession:
    id: str
    user_id: str
    project_id: str
    language_id: str
    alive: bool = True
    _proc: subprocess.Popen[bytes] | None = None
    _next_id: int = 1
    _listeners: list[MessageCb] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def request(self, method: str, params: dict[str, Any] | None = None) -> int:
        with self._lock:
            req_id = self._next_id
            self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        self._send(payload)
        return req_id

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._send(payload)

    def _send(self, payload: dict[str, Any]) -> None:
        proc = self._proc
        if not proc or not proc.stdin:
            raise RuntimeError("LSP process dead")
        raw = json.dumps(payload).encode("utf-8")
        with self._lock:  # one whole message at a time
            proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(raw) + raw)
            proc.stdin.flush()


_sessions: dict[str, LspSession] = {}
_lock = threading.Lock()


def get_session(session_id: str) -> LspSession | None:
    with _lock:
        return _sessions.get(session_id)


def available_servers() -> dict[str, bool]:
    out: dict[str, bool] = {}
    for lang in set(SERVERS) | {"rust"}:
        out[lang] = resolve_server_cmd(lang) is not None
    return out


def _read_loop(session: LspSession) -> None:
    proc = session._proc
    if not proc or not proc.stdout:
        return
    while session.alive:
        header = proc.stdout.readline().decode("ascii", "replace")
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
            if blank in (b"\n", b"\r\n", b""):
                break
        body = proc.stdout.read(length)
        try:
            msg = json.loads(body)
        except json.JSONDecodeError:
            continue
        with session._lock:
            listeners = list(session._listeners)
        for cb in listeners:
            try:
                cb(msg)
            except Exception:  # noqa: BLE001
                pass
    session.alive = False


def start_session(*, user_id: uuid.UUID, project_id: uuid.UUID, language_id: str, client_init: bool = False) -> LspSession:
    cmd = resolve_server_cmd(language_id)
    if not cmd:
        raise RuntimeError(
            f"No language server for {language_id}. Install pyright / typescript-language-server / rust-analyzer."
        )
    root = project_root(project_id)
    root.mkdir(parents=True, exist_ok=True)
    sid = uuid.uuid4().hex[:12]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,  # nobody reads it, and a full pipe would freeze the server
        cwd=str(root),
    )
    session = LspSession(
        id=sid,
        user_id=str(user_id),
        project_id=str(project_id),
        language_id=language_id,
        _proc=proc,
    )
    with _lock:
        _sessions[sid] = session
    threading.Thread(target=_read_loop, args=(session,), daemon=True, name=f"lsp-{sid}").start()
    if client_init:  # the editor introduces itself to the server, and says what it can do
        return session
    root_uri = root.resolve().as_uri()
    session.request(
        "initialize",
        {
            "processId": os.getpid(),
            "rootUri": root_uri,
            "capabilities": {
                "textDocument": {
                    "synchronization": {"didSave": True},
                    "completion": {"completionItem": {"snippetSupport": True}},
                    "hover": {"contentFormat": ["markdown", "plaintext"]},
                    "definition": {"linkSupport": True},
                    "references": {},
                    "rename": {"prepareSupport": True},
                    "codeAction": {},
                    "formatting": {},
                    "publishDiagnostics": {},
                }
            },
            "workspaceFolders": [{"uri": root_uri, "name": root.name}],
        },
    )
    session.notify("initialized", {})
    return session


def subscribe(session_id: str, cb: MessageCb) -> None:
    session = get_session(session_id)
    if not session:
        raise KeyError("session not found")
    with session._lock:
        session._listeners.append(cb)


def send_raw(session_id: str, message: dict[str, Any]) -> None:
    session = get_session(session_id)
    if not session:
        raise KeyError("session not found")
    session._send(message)


def close_session(session_id: str) -> None:
    session = get_session(session_id)
    if not session:
        return
    session.alive = False
    try:
        session.notify("exit", {})
    except Exception:  # noqa: BLE001
        pass
    if session._proc:
        try:
            session._proc.terminate()
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        _sessions.pop(session_id, None)
