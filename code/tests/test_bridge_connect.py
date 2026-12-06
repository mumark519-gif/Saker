"""Saker Connect: a folder on the person's computer behaves like any project for the API and agents."""

import threading
import uuid

import pytest
from fastapi.testclient import TestClient

from app.agent.tools import execute_tool
from app.main import app
from app.services import bridge

client = TestClient(app)


@pytest.fixture(autouse=True)
def _memory_transport():
    bridge.use_memory_transport()
    yield
    bridge.use_memory_transport()


def _auth_headers() -> dict[str, str]:
    email = f"conn-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Conn User"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    csrf = login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""
    return {"X-CSRF-Token": csrf}


class FakeComputer:
    """Answers requests the way saker-connect.mjs does, from an in-memory folder."""

    def __init__(self, ws):
        self.ws = ws
        self.files = {"README.md": "# hello\n", "src/app.py": "print('v1')\n"}
        self.ran: list[str] = []

    def serve(self, n: int) -> None:
        for _ in range(n):
            msg = self.ws.receive_json()
            if msg.get("type") != "req":
                continue
            op, args = msg["op"], msg["args"]
            ok, result, error = True, None, None
            if op == "tree":
                result = [{"path": p, "type": "file"} for p in sorted(self.files)]
            elif op == "read":
                if args["path"] in self.files:
                    result = self.files[args["path"]]
                else:
                    ok, error = False, "File not found"
            elif op == "write":
                self.files[args["path"]] = args["content"]
                result = True
            elif op == "search":
                result = [{"path": p, "line": 1, "snippet": t.strip()} for p, t in self.files.items() if args["query"] in t]
            elif op == "exec":
                self.ran.append(args["command"])
                result = {"exit_code": 0, "stdout": "2 passed\n", "stderr": ""}
            self.ws.send_json({"type": "res", "id": msg["id"], "ok": ok, "result": result, "error": error, "status": 404 if not ok else None})


def _connect(headers, code, path="/home/me/shop"):
    ws = client.websocket_connect("/api/bridge/ws").__enter__()
    ws.send_json({"type": "hello", "code": code, "folder": "shop", "path": path, "os": "linux x64"})
    return ws, ws.receive_json()


def test_pair_connect_and_work_on_the_computer():
    headers = _auth_headers()
    code = client.post("/api/bridge/pair", headers=headers).json()["code"]
    assert len(code) == 9 and code[4] == "-"
    ws, welcome = _connect(headers, code)
    try:
        assert welcome["type"] == "welcome" and welcome["token"].startswith("sk_conn_")
        pid = welcome["project_id"]
        projects = client.get("/api/projects", headers=headers).json()
        mine = next(p for p in projects if p["id"] == pid)
        assert mine["local_path"] == "/home/me/shop" and mine["name"] == "shop"
        assert client.get(f"/api/bridge/projects/{pid}/status", headers=headers).json()["online"] is True

        computer = FakeComputer(ws)
        server = threading.Thread(target=computer.serve, args=(6,), daemon=True)
        server.start()
        # The file tree and file reads in the app come from the computer.
        tree = client.get(f"/api/projects/{pid}/files/tree", headers=headers).json()["entries"]
        assert [e["path"] for e in tree] == ["README.md", "src/app.py"]
        assert client.get(f"/api/projects/{pid}/files/content", params={"path": "src/app.py"}, headers=headers).json()["content"] == "print('v1')\n"
        # Agent tools edit and run commands there too.
        out = execute_tool(uuid.UUID(pid), "edit_file", {"path": "src/app.py", "old_string": "v1", "new_string": "v2"})
        assert out["ok"] and "+print('v2')" in out["diff"]
        hits = execute_tool(uuid.UUID(pid), "search_code", {"query": "v2"})
        assert hits["hits"][0]["path"] == "src/app.py"
        ran = execute_tool(uuid.UUID(pid), "run_terminal", {"command": "pytest -q"}, approve_dangerous=True)
        assert ran["ok"] and ran["stdout"] == "2 passed\n"
        server.join(timeout=10)
        assert computer.files["src/app.py"] == "print('v2')\n" and computer.ran == ["pytest -q"]
    finally:
        ws.__exit__(None, None, None)


def test_reconnect_with_saved_token_and_offline_message():
    headers = _auth_headers()
    code = client.post("/api/bridge/pair", headers=headers).json()["code"]
    ws, welcome = _connect(headers, code)
    token, pid = welcome["token"], welcome["project_id"]
    ws.__exit__(None, None, None)
    # The code works once only.
    ws2, again = _connect(headers, code, path="/elsewhere")
    assert again["type"] == "error"
    ws2.__exit__(None, None, None)
    # Offline: a clear message instead of a hang.
    bridge.set_offline(uuid.UUID(pid))
    r = client.get(f"/api/projects/{pid}/files/tree", headers=headers)
    assert r.status_code == 409 and "isn't connected" in r.json()["detail"]
    # Reconnect with the saved token: same project, no new token.
    ws3 = client.websocket_connect("/api/bridge/ws").__enter__()
    ws3.send_json({"type": "hello", "token": token, "folder": "shop", "path": "/home/me/shop"})
    back = ws3.receive_json()
    assert back["type"] == "welcome" and back["project_id"] == pid and back["token"] is None
    ws3.__exit__(None, None, None)


def test_paths_are_checked_before_leaving_the_server():
    from fastapi import HTTPException

    from app.services import files as file_service

    for bad in ["../etc/passwd", "a/../../x", "~/x", "C:/Windows/x", " x"]:
        with pytest.raises(HTTPException):
            file_service._clean(bad)
    assert file_service._clean("src/a.py") == "src/a.py"
    # A leading "/" means the top of the shared folder, exactly as on the server.
    assert file_service._clean("/etc/passwd") == "etc/passwd"


def test_bad_hello_is_refused():
    ws = client.websocket_connect("/api/bridge/ws").__enter__()
    ws.send_json({"type": "hello", "code": "NOPE-NOPE"})
    assert ws.receive_json()["type"] == "error"
    ws.__exit__(None, None, None)
