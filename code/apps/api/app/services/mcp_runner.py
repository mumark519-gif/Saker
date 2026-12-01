"""MCP transport runner — real stdio JSON-RPC probe/call; HTTP/SSE fail closed honestly."""

from __future__ import annotations

import json
import logging
import os
import shlex
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "2024-11-05"
CLIENT_INFO = {"name": "kernel-ai", "version": "1.0.0"}


@dataclass
class McpProbeResult:
    status: str
    tools: list[dict[str, Any]]
    note: str
    server_info: dict[str, Any] | None = None
    resources: list[dict[str, Any]] | None = None
    prompts: list[dict[str, Any]] | None = None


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


class StdioMcpSession:
    """Newline-delimited JSON-RPC over a child process stdin/stdout."""

    def __init__(self, command: str, *, timeout: float = 20.0, env: dict[str, str] | None = None):
        self.command = command.strip()
        self.timeout = timeout
        self.env = env
        self._proc: subprocess.Popen[str] | None = None
        self._buf = ""
        self._lock = threading.Lock()
        self._next_id = 1

    def start(self) -> None:
        if not self.command:
            raise RuntimeError("stdio MCP requires a command")
        try:
            # posix=True yields cleaner quote handling for paths with spaces on Windows too
            args = shlex.split(self.command, posix=True)
        except ValueError as exc:
            raise RuntimeError(f"Invalid command: {exc}") from exc
        # Defensive: strip residual wrapping quotes left by odd shells
        cleaned: list[str] = []
        for a in args:
            if len(a) >= 2 and ((a[0] == a[-1] == '"') or (a[0] == a[-1] == "'")):
                cleaned.append(a[1:-1])
            else:
                cleaned.append(a)
        args = cleaned
        if not args:
            raise RuntimeError("empty command")
        proc_env = os.environ.copy()
        if self.env:
            proc_env.update({str(k): str(v) for k, v in self.env.items()})
        self._proc = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=os.getcwd(),
            env=proc_env,
        )

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if not proc:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass

    def _read_message(self, deadline: float) -> dict[str, Any]:
        proc = self._proc
        if not proc or not proc.stdout:
            raise RuntimeError("MCP process not running")
        while time.monotonic() < deadline:
            if proc.poll() is not None and not self._buf:
                err = ""
                try:
                    err = (proc.stderr.read() if proc.stderr else "") or ""
                except Exception:  # noqa: BLE001
                    pass
                raise RuntimeError(f"MCP process exited ({proc.returncode}): {err[:400]}")
            line = proc.stdout.readline()
            if not line:
                time.sleep(0.02)
                continue
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                # Skip non-JSON stdout noise
                continue
            if not isinstance(msg, dict):
                continue
            # Ignore notifications / responses without id when waiting for request replies
            return msg
        raise TimeoutError("MCP response timed out")

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            proc = self._proc
            if not proc or not proc.stdin:
                raise RuntimeError("MCP process not running")
            req_id = self._next_id
            self._next_id += 1
            payload = {"jsonrpc": "2.0", "id": req_id, "method": method}
            if params is not None:
                payload["params"] = params
            proc.stdin.write(json.dumps(payload) + "\n")
            proc.stdin.flush()
            deadline = time.monotonic() + self.timeout
            while True:
                msg = self._read_message(deadline)
                if msg.get("id") == req_id:
                    if "error" in msg and msg["error"]:
                        err = msg["error"]
                        raise RuntimeError(f"MCP error: {err}")
                    result = msg.get("result")
                    return result if isinstance(result, dict) else {"value": result}
                # Drop unrelated messages (server requests/notifications)

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        with self._lock:
            proc = self._proc
            if not proc or not proc.stdin:
                raise RuntimeError("MCP process not running")
            payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
            if params is not None:
                payload["params"] = params
            proc.stdin.write(json.dumps(payload) + "\n")
            proc.stdin.flush()

    def initialize_and_list_catalog(self) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        init = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": CLIENT_INFO,
            },
        )
        self.notify("notifications/initialized", {})
        listed = self.request("tools/list", {})
        tools = _normalize_tools(listed.get("tools") if isinstance(listed, dict) else None)
        resources: list[dict[str, Any]] = []
        prompts: list[dict[str, Any]] = []
        try:
            res = self.request("resources/list", {})
            resources = _normalize_resources(res.get("resources") if isinstance(res, dict) else None)
        except Exception:  # noqa: BLE001
            resources = []
        try:
            pr = self.request("prompts/list", {})
            prompts = _normalize_prompts(pr.get("prompts") if isinstance(pr, dict) else None)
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


def probe_stdio(command: str, *, timeout: float = 20.0, env: dict[str, str] | None = None) -> McpProbeResult:
    session = StdioMcpSession(command, timeout=timeout, env=env)
    try:
        session.start()
        info, tools, resources, prompts = session.initialize_and_list_catalog()
        return McpProbeResult(
            status="connected",
            tools=tools,
            resources=resources,
            prompts=prompts,
            note=f"stdio handshake ok · {len(tools)} tool(s) · {len(resources)} resource(s) · {len(prompts)} prompt(s)",
            server_info=info.get("serverInfo") if isinstance(info, dict) else None,
        )
    except Exception as exc:  # noqa: BLE001
        logger.info("MCP stdio probe failed: %s", exc)
        return McpProbeResult(status="disconnected", tools=[], note=f"stdio probe failed: {exc}")
    finally:
        session.close()


def call_stdio_tool(
    command: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    timeout: float = 30.0,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    session = StdioMcpSession(command, timeout=timeout, env=env)
    try:
        session.start()
        session.initialize_and_list_tools()
        result = session.call_tool(tool_name, arguments)
        return {"ok": True, "result": result}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    finally:
        session.close()


def read_stdio_resource(command: str, uri: str, *, env: dict[str, str] | None = None, timeout: float = 30.0) -> dict[str, Any]:
    session = StdioMcpSession(command, timeout=timeout, env=env)
    try:
        session.start()
        session.initialize_and_list_tools()
        return {"ok": True, "result": session.read_resource(uri)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    finally:
        session.close()


def get_stdio_prompt(
    command: str, name: str, arguments: dict[str, Any] | None = None, *, env: dict[str, str] | None = None, timeout: float = 30.0
) -> dict[str, Any]:
    session = StdioMcpSession(command, timeout=timeout, env=env)
    try:
        session.start()
        session.initialize_and_list_tools()
        return {"ok": True, "result": session.get_prompt(name, arguments)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    finally:
        session.close()


def probe_http(url: str, *, timeout: float = 15.0) -> McpProbeResult:
    """Best-effort streamable HTTP / JSON-RPC POST probe. Fail closed on ambiguity."""
    base = (url or "").strip()
    if not base:
        return McpProbeResult(status="disconnected", tools=[], note="missing url")
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": CLIENT_INFO,
        },
    }
    headers = {
        "content-type": "application/json",
        "accept": "application/json, text/event-stream",
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(base, json=init_body, headers=headers)
            if resp.status_code >= 400:
                return McpProbeResult(
                    status="disconnected",
                    tools=[],
                    note=f"HTTP initialize failed ({resp.status_code}): {resp.text[:200]}",
                )
            data = _parse_http_jsonrpc(resp)
            if data.get("error"):
                return McpProbeResult(status="disconnected", tools=[], note=f"HTTP initialize error: {data['error']}")
            # initialized notification (best effort)
            client.post(
                base,
                json={"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
                headers=headers,
            )
            listed = client.post(
                base,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                headers=headers,
            )
            listed_data = _parse_http_jsonrpc(listed)
            tools = _normalize_tools((listed_data.get("result") or {}).get("tools"))
            return McpProbeResult(
                status="connected",
                tools=tools,
                note=f"http handshake ok · {len(tools)} tool(s)",
                server_info=((data.get("result") or {}).get("serverInfo") if isinstance(data.get("result"), dict) else None),
            )
    except Exception as exc:  # noqa: BLE001
        return McpProbeResult(status="disconnected", tools=[], note=f"http/sse probe failed: {exc}")


def call_http_tool(url: str, tool_name: str, arguments: dict[str, Any] | None = None, *, timeout: float = 30.0) -> dict[str, Any]:
    base = (url or "").strip()
    if not base:
        return {"ok": False, "error": "missing url"}
    headers = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
    try:
        with httpx.Client(timeout=timeout) as client:
            client.post(
                base,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {},
                        "clientInfo": CLIENT_INFO,
                    },
                },
                headers=headers,
            )
            client.post(
                base,
                json={"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
                headers=headers,
            )
            resp = client.post(
                base,
                json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": arguments or {}},
                },
                headers=headers,
            )
            data = _parse_http_jsonrpc(resp)
            if data.get("error"):
                return {"ok": False, "error": str(data["error"])}
            return {"ok": True, "result": data.get("result")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def _parse_http_jsonrpc(resp: httpx.Response) -> dict[str, Any]:
    ctype = (resp.headers.get("content-type") or "").lower()
    text = resp.text or ""
    if "text/event-stream" in ctype:
        for line in text.splitlines():
            if line.startswith("data:"):
                chunk = line[5:].strip()
                if not chunk or chunk == "[DONE]":
                    continue
                try:
                    return json.loads(chunk)
                except json.JSONDecodeError:
                    continue
        raise RuntimeError("no JSON payload in SSE response")
    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"non-JSON response: {text[:200]}") from exc
    return data if isinstance(data, dict) else {"result": data}


def probe_server(
    *, transport: str, command: str | None, url: str | None, env: dict[str, str] | None = None
) -> McpProbeResult:
    t = (transport or "stdio").lower()
    if t == "stdio":
        return probe_stdio(command or "", env=env)
    if t in {"http", "sse"}:
        # SSE URLs often share streamable-HTTP endpoints; try POST handshake.
        return probe_http(url or "")
    return McpProbeResult(status="disconnected", tools=[], note=f"unsupported transport: {t}")


def call_mcp_tool(
    *,
    transport: str,
    command: str | None,
    url: str | None,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    t = (transport or "stdio").lower()
    if t == "stdio":
        return call_stdio_tool(command or "", tool_name, arguments, env=env)
    if t in {"http", "sse"}:
        return call_http_tool(url or "", tool_name, arguments)
    return {"ok": False, "error": f"unsupported transport: {t}"}


def read_mcp_resource(
    *,
    transport: str,
    command: str | None,
    url: str | None,
    uri: str,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    t = (transport or "stdio").lower()
    if t == "stdio":
        return read_stdio_resource(command or "", uri, env=env)
    return {"ok": False, "error": f"resources/read not supported for transport: {t}"}


def get_mcp_prompt(
    *,
    transport: str,
    command: str | None,
    url: str | None,
    name: str,
    arguments: dict[str, Any] | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    t = (transport or "stdio").lower()
    if t == "stdio":
        return get_stdio_prompt(command or "", name, arguments, env=env)
    return {"ok": False, "error": f"prompts/get not supported for transport: {t}"}
