"""MCP client: stdio, streamable HTTP and legacy HTTP+SSE transports.

Every call opens a short session (initialize → request → close). Nothing is invented: if a
server can't be reached or answers badly, the result says so.

Safety (see services/mcp_policy.py):
* stdio commands must pass the policy (off / allowlist / open) every time they start, not only
  when saved, so tightening the policy also stops servers that were added earlier.
* stdio processes get a clean environment (never the API's own secrets), a throwaway working
  directory, CPU and file-size limits, their own process group, and a real timeout.
* HTTP URLs are re-checked against private networks before each session; redirects are not
  followed and response sizes are capped.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.config import get_settings
from app.services.mcp_policy import (
    McpPolicyError,
    check_stdio_command,
    check_url,
    clean_env,
    clean_headers,
)

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "2025-06-18"
CLIENT_INFO = {"name": "saker-ai", "version": "1.0.0"}
MAX_LIST_PAGES = 10


@dataclass
class McpProbeResult:
    status: str
    tools: list[dict[str, Any]]
    note: str
    server_info: dict[str, Any] | None = None
    resources: list[dict[str, Any]] | None = None
    prompts: list[dict[str, Any]] | None = None


class McpError(RuntimeError):
    pass


class McpAuthRequired(McpError):
    """The server answered 401: it needs a sign-in (or a new token)."""

    def __init__(self, message: str = "This server needs you to sign in.", challenge: str | None = None):
        super().__init__(message)
        self.challenge = challenge


def _normalize_tools(raw: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for t in raw or []:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or "").strip()
        if not name:
            continue
        out.append(
            {
                "name": name,
                "description": str(t.get("description") or "")[:500],
                "inputSchema": t.get("inputSchema") or t.get("input_schema") or {"type": "object"},
                **({"annotations": t["annotations"]} if isinstance(t.get("annotations"), dict) else {}),
            }
        )
    return out


def _normalize_resources(raw: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in raw or []:
        if not isinstance(r, dict):
            continue
        uri = str(r.get("uri") or "").strip()
        if not uri:
            continue
        out.append(
            {
                "uri": uri,
                "name": str(r.get("name") or uri)[:200],
                "description": str(r.get("description") or "")[:500],
                "mimeType": r.get("mimeType") or r.get("mime_type"),
            }
        )
    return out


def _normalize_prompts(raw: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in raw or []:
        if not isinstance(p, dict):
            continue
        name = str(p.get("name") or "").strip()
        if not name:
            continue
        out.append(
            {
                "name": name,
                "description": str(p.get("description") or "")[:500],
                "arguments": p.get("arguments") or [],
            }
        )
    return out


class _McpSession:
    """Protocol steps shared by every transport. Subclasses implement start/close/request/notify."""

    timeout: float

    def start(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:  # pragma: no cover
        raise NotImplementedError

    def __enter__(self) -> "_McpSession":
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def initialize(self) -> dict[str, Any]:
        init = self.request(
            "initialize",
            {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
        )
        self.on_initialized(init)
        self.notify("notifications/initialized", {})
        return init

    def on_initialized(self, init: dict[str, Any]) -> None:
        return None

    def _list(self, method: str, key: str) -> list[Any]:
        items: list[Any] = []
        cursor: str | None = None
        for _ in range(MAX_LIST_PAGES):
            res = self.request(method, {"cursor": cursor} if cursor else {})
            items.extend(res.get(key) or [])
            cursor = res.get("nextCursor")
            if not cursor:
                break
        return items

    def initialize_and_list_catalog(
        self,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        init = self.initialize()
        caps = init.get("capabilities") if isinstance(init.get("capabilities"), dict) else None
        tools = _normalize_tools(self._list("tools/list", "tools"))
        resources: list[dict[str, Any]] = []
        prompts: list[dict[str, Any]] = []
        # Only ask for what the server says it has (or ask anyway if it didn't say).
        if caps is None or "resources" in caps:
            try:
                resources = _normalize_resources(self._list("resources/list", "resources"))
            except Exception:  # noqa: BLE001
                resources = []
        if caps is None or "prompts" in caps:
            try:
                prompts = _normalize_prompts(self._list("prompts/list", "prompts"))
            except Exception:  # noqa: BLE001
                prompts = []
        return init, tools, resources, prompts

    def initialize_and_list_tools(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        init, tools, _, _ = self.initialize_and_list_catalog()
        return init, tools

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("tools/call", {"name": name, "arguments": arguments or {}})

    def read_resource(self, uri: str) -> dict[str, Any]:
        return self.request("resources/read", {"uri": uri})

    def get_prompt(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("prompts/get", {"name": name, "arguments": arguments or {}})


# --------------------------------------------------------------------------------------------
# stdio
# --------------------------------------------------------------------------------------------

_EOF = object()


def _child_limits() -> Any:
    """Build the pre-exec hook in the parent so the child does no imports or settings work."""
    import resource

    s = get_settings()
    cpu = max(1, int(s.mcp_stdio_cpu_seconds))
    mem = int(s.mcp_stdio_memory_mb) * 1024 * 1024 if s.mcp_stdio_memory_mb > 0 else 0
    fsize = 200 * 1024 * 1024

    def apply() -> None:  # pragma: no cover - runs in the child process
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize, fsize))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        if mem:
            resource.setrlimit(resource.RLIMIT_AS, (mem, mem))

    return apply


class StdioMcpSession(_McpSession):
    """Newline-delimited JSON-RPC over a child process's stdin/stdout."""

    def __init__(self, command: str, *, timeout: float = 20.0, env: dict[str, str] | None = None):
        self.command = (command or "").strip()
        self.timeout = timeout
        self.env = env
        self._proc: subprocess.Popen[str] | None = None
        self._workdir: str | None = None
        self._lines: queue.Queue[Any] = queue.Queue()
        self._stderr_tail = ""
        self._lock = threading.Lock()
        self._next_id = 1

    def _base_env(self) -> dict[str, str]:
        assert self._workdir
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": self._workdir,
            "TMPDIR": self._workdir,
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "NO_COLOR": "1",
        }
        if sys.platform == "win32":  # pragma: no cover - local dev on Windows
            for key in ("SYSTEMROOT", "COMSPEC", "PATHEXT", "APPDATA", "LOCALAPPDATA", "USERPROFILE"):
                if os.environ.get(key):
                    env[key] = os.environ[key]
        return env

    def start(self) -> None:
        try:
            args = check_stdio_command(self.command)
        except McpPolicyError as exc:
            raise McpError(str(exc)) from exc
        user_env = clean_env(self.env)
        self._workdir = tempfile.mkdtemp(prefix="saker-mcp-")
        proc_env = self._base_env()
        proc_env.update(user_env)
        kwargs: dict[str, Any] = {}
        if os.name == "posix":
            kwargs["preexec_fn"] = _child_limits()
            kwargs["start_new_session"] = True
        try:
            self._proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=self._workdir,
                env=proc_env,
                **kwargs,
            )
        except FileNotFoundError as exc:
            self.close()
            raise McpError(f"Couldn't find the program “{args[0]}” on the server.") from exc
        except OSError as exc:
            self.close()
            raise McpError(f"Couldn't start the server: {exc}") from exc
        threading.Thread(target=self._pump_stdout, daemon=True).start()
        threading.Thread(target=self._pump_stderr, daemon=True).start()

    def _pump_stdout(self) -> None:
        proc = self._proc
        if not proc or not proc.stdout:
            return
        limit = get_settings().mcp_max_response_bytes
        try:
            while True:
                line = proc.stdout.readline(limit + 1)
                if not line:
                    break
                if len(line) > limit and not line.endswith("\n"):
                    # Oversized message: drop the rest of the line.
                    while True:
                        rest = proc.stdout.readline(limit)
                        if not rest or rest.endswith("\n"):
                            break
                    self._lines.put(McpError("The server sent a reply that was too large."))
                    continue
                self._lines.put(line)
        except Exception:  # noqa: BLE001
            pass
        self._lines.put(_EOF)

    def _pump_stderr(self) -> None:
        proc = self._proc
        if not proc or not proc.stderr:
            return
        try:
            for chunk in iter(lambda: proc.stderr.read(1024), ""):
                self._stderr_tail = (self._stderr_tail + chunk)[-2000:]
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                if os.name == "posix":
                    import signal

                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                else:  # pragma: no cover
                    proc.terminate()
                proc.wait(timeout=2)
            except Exception:  # noqa: BLE001
                try:
                    if os.name == "posix":
                        import signal

                        os.killpg(proc.pid, signal.SIGKILL)
                    else:  # pragma: no cover
                        proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        if self._workdir:
            shutil.rmtree(self._workdir, ignore_errors=True)
            self._workdir = None

    def _read_message(self, deadline: float) -> dict[str, Any]:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("The server took too long to answer.")
            try:
                item = self._lines.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError("The server took too long to answer.") from exc
            if item is _EOF:
                proc = self._proc
                code = proc.poll() if proc else None
                if proc and code is None:
                    try:
                        code = proc.wait(timeout=1)
                    except Exception:  # noqa: BLE001
                        pass
                tail = self._stderr_tail.strip()[-400:]
                raise McpError(f"The server stopped (exit code {code}). {tail}".strip())
            if isinstance(item, Exception):
                raise item
            line = str(item).strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue  # stdout noise
            if isinstance(msg, dict):
                return msg

    def _write(self, payload: dict[str, Any]) -> None:
        proc = self._proc
        if not proc or not proc.stdin:
            raise McpError("The server isn't running.")
        try:
            proc.stdin.write(json.dumps(payload) + "\n")
            proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise McpError(f"The server stopped. {self._stderr_tail.strip()[-400:]}".strip()) from exc

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            req_id = self._next_id
            self._next_id += 1
            payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
            if params is not None:
                payload["params"] = params
            self._write(payload)
            deadline = time.monotonic() + self.timeout
            while True:
                msg = self._read_message(deadline)
                if msg.get("id") == req_id and "method" not in msg:
                    return _unwrap(msg)
                if "method" in msg and "id" in msg:
                    # Server-to-client request (sampling, roots, elicitation): we support none.
                    self._write(
                        {
                            "jsonrpc": "2.0",
                            "id": msg["id"],
                            "error": {"code": -32601, "message": "Not supported by Saker"},
                        }
                    )

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        with self._lock:
            payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
            if params is not None:
                payload["params"] = params
            self._write(payload)


def _unwrap(msg: dict[str, Any]) -> dict[str, Any]:
    err = msg.get("error")
    if err:
        text = err.get("message") if isinstance(err, dict) else str(err)
        raise McpError(f"The server returned an error: {text}")
    result = msg.get("result")
    return result if isinstance(result, dict) else {"value": result}


# --------------------------------------------------------------------------------------------
# Streamable HTTP
# --------------------------------------------------------------------------------------------


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=False)


def _read_capped(resp: httpx.Response) -> str:
    limit = get_settings().mcp_max_response_bytes
    size = 0
    chunks: list[bytes] = []
    for chunk in resp.iter_bytes():
        size += len(chunk)
        if size > limit:
            raise McpError("The server sent a reply that was too large.")
        chunks.append(chunk)
    return b"".join(chunks).decode(resp.encoding or "utf-8", errors="replace")


def _sse_events(text: str) -> list[tuple[str, str]]:
    events: list[tuple[str, str]] = []
    event, data = "message", []
    for line in text.splitlines() + [""]:
        if not line:
            if data:
                events.append((event, "\n".join(data)))
            event, data = "message", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    return events


class HttpMcpSession(_McpSession):
    """Streamable HTTP: JSON-RPC over POST, answered with JSON or a short event stream."""

    def __init__(self, url: str, *, timeout: float = 30.0, headers: dict[str, str] | None = None):
        self.url = (url or "").strip()
        self.timeout = timeout
        self.headers = headers
        self._client: httpx.Client | None = None
        self._session_id: str | None = None
        self._protocol: str | None = None
        self._next_id = 1

    def start(self) -> None:
        try:
            self.url = check_url(self.url)
            self._extra = clean_headers(self.headers)
        except McpPolicyError as exc:
            raise McpError(str(exc)) from exc
        self._client = _client(self.timeout)

    def close(self) -> None:
        client = self._client
        self._client = None
        if not client:
            return
        if self._session_id:
            try:
                client.delete(self.url, headers=self._headers())
            except Exception:  # noqa: BLE001
                pass
        client.close()

    def on_initialized(self, init: dict[str, Any]) -> None:
        self._protocol = str(init.get("protocolVersion") or PROTOCOL_VERSION)

    def _headers(self) -> dict[str, str]:
        h = dict(self._extra)
        h["content-type"] = "application/json"
        h["accept"] = "application/json, text/event-stream"
        if self._session_id:
            h["mcp-session-id"] = self._session_id
        if self._protocol:
            h["mcp-protocol-version"] = self._protocol
        return h

    def _post(self, payload: dict[str, Any]) -> tuple[httpx.Response, str]:
        if not self._client:
            raise McpError("Not connected.")
        with self._client.stream("POST", self.url, json=payload, headers=self._headers()) as resp:
            body = _read_capped(resp)
        if resp.is_redirect:
            raise McpError("The server tried to redirect. Use its final address instead.")
        if resp.status_code == 401:
            if any(k.lower() == "authorization" for k in self._extra):
                raise McpAuthRequired(
                    "The server didn't accept the sign-in or key. Sign in again or check the Authorization header.",
                    resp.headers.get("www-authenticate"),
                )
            raise McpAuthRequired(challenge=resp.headers.get("www-authenticate"))
        if resp.status_code == 403:
            raise McpError("The server refused access. Check the headers (for example the Authorization key).")
        if resp.status_code == 404 and self._session_id:
            raise McpError("The server ended the session. Try again.")
        if resp.status_code >= 400:
            raise McpError(f"The server answered with HTTP {resp.status_code}: {body[:200]}")
        sid = resp.headers.get("mcp-session-id")
        if sid:
            self._session_id = sid
        return resp, body

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        resp, body = self._post(payload)
        ctype = (resp.headers.get("content-type") or "").lower()
        if "text/event-stream" in ctype:
            for _, data in _sse_events(body):
                try:
                    msg = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict) and msg.get("id") == req_id and "method" not in msg:
                    return _unwrap(msg)
            raise McpError("The server's reply didn't include an answer.")
        try:
            msg = json.loads(body)
        except json.JSONDecodeError as exc:
            raise McpError(f"The server's reply wasn't JSON: {body[:200]}") from exc
        if isinstance(msg, list):  # batched reply
            msg = next((m for m in msg if isinstance(m, dict) and m.get("id") == req_id), {})
        if not isinstance(msg, dict):
            raise McpError("The server's reply didn't include an answer.")
        return _unwrap(msg)

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        try:
            self._post(payload)
        except McpError:
            pass  # notifications are best effort


# --------------------------------------------------------------------------------------------
# Legacy HTTP+SSE (protocol 2024-11-05): GET opens a stream that names a POST endpoint;
# replies arrive on the stream.
# --------------------------------------------------------------------------------------------


class LegacySseMcpSession(_McpSession):
    def __init__(self, url: str, *, timeout: float = 30.0, headers: dict[str, str] | None = None):
        self.url = (url or "").strip()
        self.timeout = timeout
        self.headers = headers
        self._client: httpx.Client | None = None
        self._stream_cm: Any = None
        self._endpoint: str | None = None
        self._messages: queue.Queue[Any] = queue.Queue()
        self._ready = threading.Event()
        self._next_id = 1

    def start(self) -> None:
        try:
            self.url = check_url(self.url)
            self._extra = clean_headers(self.headers)
        except McpPolicyError as exc:
            raise McpError(str(exc)) from exc
        self._client = httpx.Client(
            timeout=httpx.Timeout(self.timeout, read=None), follow_redirects=False
        )
        threading.Thread(target=self._pump, daemon=True).start()
        if not self._ready.wait(self.timeout):
            self.close()
            raise McpError("The server didn't open its event stream in time.")
        if not self._endpoint:
            self.close()
            try:
                item = self._messages.get_nowait()
            except queue.Empty:
                item = None
            if isinstance(item, Exception):
                raise item
            raise McpError("The server's event stream didn't say where to send messages.")

    def _pump(self) -> None:
        client = self._client
        if not client:
            return
        limit = get_settings().mcp_max_response_bytes
        try:
            headers = {**self._extra, "accept": "text/event-stream"}
            with client.stream("GET", self.url, headers=headers) as resp:
                if resp.status_code == 401:
                    self._messages.put(McpAuthRequired(challenge=resp.headers.get("www-authenticate")))
                    self._ready.set()
                    return
                if resp.status_code >= 400:
                    self._messages.put(McpError(f"The server answered with HTTP {resp.status_code}."))
                    self._ready.set()
                    return
                event, data, size = "message", [], 0
                for line in resp.iter_lines():
                    if self._client is None:
                        return
                    size += len(line)
                    if size > limit:
                        self._messages.put(McpError("The server sent a reply that was too large."))
                        data, size = [], 0
                        continue
                    if line == "":
                        payload = "\n".join(data)
                        if event == "endpoint" and payload:
                            endpoint = urljoin(self.url, payload.strip())
                            if urlparse(endpoint).netloc != urlparse(self.url).netloc:
                                self._messages.put(McpError("The server asked to send messages to a different site."))
                            else:
                                self._endpoint = endpoint
                            self._ready.set()
                        elif payload:
                            try:
                                self._messages.put(json.loads(payload))
                            except json.JSONDecodeError:
                                pass
                        event, data, size = "message", [], 0
                    elif line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data.append(line[5:].lstrip())
        except Exception as exc:  # noqa: BLE001
            self._messages.put(McpError(f"The event stream closed: {exc}"))
        finally:
            self._ready.set()
            self._messages.put(_EOF)

    def close(self) -> None:
        client = self._client
        self._client = None
        if client:
            client.close()

    def _send(self, payload: dict[str, Any]) -> None:
        if not self._client or not self._endpoint:
            raise McpError("Not connected.")
        resp = self._client.post(
            self._endpoint,
            json=payload,
            headers={**self._extra, "content-type": "application/json"},
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            raise McpError(f"The server answered with HTTP {resp.status_code}: {resp.text[:200]}")

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        self._send(payload)
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("The server took too long to answer.")
            try:
                item = self._messages.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError("The server took too long to answer.") from exc
            if item is _EOF:
                raise McpError("The server closed the connection.")
            if isinstance(item, Exception):
                raise item
            if isinstance(item, dict) and item.get("id") == req_id and "method" not in item:
                return _unwrap(item)

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        try:
            self._send(payload)
        except McpError:
            pass


# --------------------------------------------------------------------------------------------
# Entry points used by the router and the agent
# --------------------------------------------------------------------------------------------


def open_session(
    *, transport: str, command: str | None, url: str | None, secrets: dict[str, str] | None, timeout: float
) -> _McpSession:
    t = (transport or "stdio").lower()
    if t == "stdio":
        return StdioMcpSession(command or "", timeout=timeout, env=secrets)
    if t == "http":
        return HttpMcpSession(url or "", timeout=timeout, headers=secrets)
    if t == "sse":
        return LegacySseMcpSession(url or "", timeout=timeout, headers=secrets)
    raise McpError(f"Unsupported connection type: {t}")


def _friendly(exc: Exception) -> str:
    if isinstance(exc, (McpError, McpPolicyError, TimeoutError)):
        return str(exc)
    if isinstance(exc, httpx.ConnectError):
        return "Couldn't connect to the server."
    if isinstance(exc, httpx.TimeoutException):
        return "The server took too long to answer."
    return f"Something went wrong talking to the server: {exc}"


def _probe(session_factory: Any) -> McpProbeResult:
    try:
        with session_factory() as session:
            info, tools, resources, prompts = session.initialize_and_list_catalog()
    except McpAuthRequired as exc:
        return McpProbeResult(status="needs_auth", tools=[], note=str(exc))
    except Exception as exc:  # noqa: BLE001
        logger.info("MCP probe failed: %s", exc)
        return McpProbeResult(status="disconnected", tools=[], note=_friendly(exc))
    parts = [f"{len(tools)} tool{'s' if len(tools) != 1 else ''}"]
    if resources:
        parts.append(f"{len(resources)} resource{'s' if len(resources) != 1 else ''}")
    if prompts:
        parts.append(f"{len(prompts)} prompt{'s' if len(prompts) != 1 else ''}")
    return McpProbeResult(
        status="connected",
        tools=tools,
        resources=resources,
        prompts=prompts,
        note="Connected. Found " + ", ".join(parts) + ".",
        server_info=info.get("serverInfo") if isinstance(info, dict) else None,
    )


def _run(session_factory: Any, action: Any) -> dict[str, Any]:
    try:
        with session_factory() as session:
            session.initialize()
            return {"ok": True, "result": action(session)}
    except McpAuthRequired as exc:
        return {"ok": False, "error": str(exc), "auth_required": True}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": _friendly(exc)}


def probe_stdio(command: str, *, timeout: float = 20.0, env: dict[str, str] | None = None) -> McpProbeResult:
    return _probe(lambda: StdioMcpSession(command, timeout=timeout, env=env))


def call_stdio_tool(
    command: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    timeout: float = 30.0,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    return _run(lambda: StdioMcpSession(command, timeout=timeout, env=env), lambda s: s.call_tool(tool_name, arguments))


def probe_http(url: str, *, timeout: float = 15.0, headers: dict[str, str] | None = None) -> McpProbeResult:
    return _probe(lambda: HttpMcpSession(url, timeout=timeout, headers=headers))


def probe_server(
    *, transport: str, command: str | None, url: str | None, env: dict[str, str] | None = None, timeout: float = 20.0
) -> McpProbeResult:
    return _probe(lambda: open_session(transport=transport, command=command, url=url, secrets=env, timeout=timeout))


def call_mcp_tool(
    *,
    transport: str,
    command: str | None,
    url: str | None,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    env: dict[str, str] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    return _run(
        lambda: open_session(transport=transport, command=command, url=url, secrets=env, timeout=timeout),
        lambda s: s.call_tool(tool_name, arguments),
    )


def read_mcp_resource(
    *,
    transport: str,
    command: str | None,
    url: str | None,
    uri: str,
    env: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    return _run(
        lambda: open_session(transport=transport, command=command, url=url, secrets=env, timeout=timeout),
        lambda s: s.read_resource(uri),
    )


def get_mcp_prompt(
    *,
    transport: str,
    command: str | None,
    url: str | None,
    name: str,
    arguments: dict[str, Any] | None = None,
    env: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    return _run(
        lambda: open_session(transport=transport, command=command, url=url, secrets=env, timeout=timeout),
        lambda s: s.get_prompt(name, arguments),
    )
