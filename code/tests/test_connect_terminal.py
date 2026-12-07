"""The IDE terminal on a Saker Connect folder opens on the person's own computer.

End to end with the real saker-connect.mjs: a live API server, Node running the script in a folder, a terminal opened
through the bridge, and a command that runs there."""

import os
import shutil
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

import pytest
import uvicorn
from app.main import app
from app.services import bridge
from app.services import pty_sessions as pty
from fastapi.testclient import TestClient

SCRIPT = Path(__file__).resolve().parents[1] / "apps" / "web" / "public" / "saker-connect.mjs"
client = TestClient(app)

def _node_major() -> int:
    try:
        return int(subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")[0])
    except Exception:  # noqa: BLE001
        return 0


pytestmark = pytest.mark.skipif(not shutil.which("script") or _node_major() < 22, reason="needs Node 22+ and script")


def _auth_headers() -> dict[str, str]:
    email = f"term-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Term User"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    return {"X-CSRF-Token": login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""}


def _server():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", ws="websockets"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return server, port


def test_terminal_runs_on_the_connected_computer(tmp_path):
    bridge.use_memory_transport()
    headers = _auth_headers()
    code = client.post("/api/bridge/pair", headers=headers).json()["code"]
    folder = tmp_path / "shop"
    folder.mkdir()
    (folder / "only-here.txt").write_text("hi")
    server, port = _server()
    node = subprocess.Popen(["node", str(SCRIPT), "--server", f"http://127.0.0.1:{port}", "--dir", str(folder), "--yes", code],
                            env={**os.environ, "HOME": str(tmp_path)}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        project = None
        for _ in range(100):
            project = next((p for p in client.get("/api/projects", headers=headers).json() if p.get("local_path") == str(folder)), None)
            if project and client.get(f"/api/bridge/projects/{project['id']}/status", headers=headers).json().get("online"):
                break
            time.sleep(0.1)
        assert project, "Saker Connect didn't connect"

        made = client.post("/api/pty/sessions", headers=headers, json={"project_id": project["id"], "cols": 100, "rows": 30})
        assert made.status_code == 200, made.text
        assert made.json()["mode"] == "computer"
        sid = made.json()["id"]
        seen = bytearray()
        pty.subscribe(sid, lambda b: seen.extend(b))
        pty.write_stdin(sid, b"ls; echo SAKER_$((40+2))\n")
        for _ in range(100):
            if b"SAKER_42" in seen:
                break
            time.sleep(0.1)
        out = seen.decode(errors="replace")
        assert "SAKER_42" in out and "only-here.txt" in out, out[-500:]
        pty.close_session(sid)
    finally:
        node.terminate()
        node.wait(timeout=5)
        server.should_exit = True
