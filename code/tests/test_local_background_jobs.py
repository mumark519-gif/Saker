"""Dev servers and watchers on the person's own computer (Saker Connect).

End to end with the real saker-connect.mjs: a live API, Node running the script in a folder, and the agent's own
tools: run_terminal with background=true starts a real web server there and says it's serving on localhost,
check_job reads its new output, stop_job stops it with what it started, a server that crashes says why, and
disconnecting stops whatever is still running. Plus the plain answers for an older Saker Connect."""

import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path

import pytest
import uvicorn
from app.agent.tools import execute_tool, tool_specs
from app.main import app
from app.services import bridge, local_jobs
from fastapi import HTTPException
from fastapi.testclient import TestClient

SCRIPT = Path(__file__).resolve().parents[1] / "apps" / "web" / "public" / "saker-connect.mjs"
client = TestClient(app)


def _node_major() -> int:
    try:
        return int(subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")[0])
    except Exception:  # noqa: BLE001
        return 0


needs_node = pytest.mark.skipif(_node_major() < 22 or sys.platform == "win32", reason="needs Node 22+ on macOS or Linux")


def _auth_headers() -> dict[str, str]:
    email = f"jobs-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Jobs User"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    return {"X-CSRF-Token": login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""}


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _server():
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", ws="websockets"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return server, port


def _serving(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/hello.txt", timeout=2) as r:
            return r.read() == b"from your computer"
    except Exception:  # noqa: BLE001
        return False


def _connect(tmp_path):
    bridge.use_memory_transport()
    headers = _auth_headers()
    code = client.post("/api/bridge/pair", headers=headers).json()["code"]
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "hello.txt").write_text("from your computer")
    server, port = _server()
    node = subprocess.Popen(["node", str(SCRIPT), "--server", f"http://127.0.0.1:{port}", "--dir", str(folder), "--yes", code],
                            env={**os.environ, "HOME": str(tmp_path)}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    project = None
    for _ in range(100):
        project = next((p for p in client.get("/api/projects", headers=headers).json() if p.get("local_path") == str(folder)), None)
        if project and client.get(f"/api/bridge/projects/{project['id']}/status", headers=headers).json().get("online"):
            break
        time.sleep(0.1)
    assert project, "Saker Connect didn't connect"
    return server, node, uuid.UUID(project["id"])


@needs_node
def test_a_dev_server_runs_on_the_persons_computer_end_to_end(tmp_path):
    server, node, pid = _connect(tmp_path)
    web = _free_port()
    try:
        # The tools are offered for a folder on the person's computer even without the cloud computer.
        assert {"check_job", "stop_job"} <= {s["name"] for s in tool_specs(on_computer=True)}

        # A parent that starts a child, like npm starting vite: stop_job must stop both.
        command = f"sh -c '{sys.executable} -u -m http.server {web} --bind 127.0.0.1' & wait"
        started = time.monotonic()
        out = execute_tool(pid, "run_terminal", {"command": command, "background": True}, approve_dangerous=True)
        took = time.monotonic() - started
        assert out["ok"] is True, out
        job = out["job"]
        assert job["status"] == "serving" and job["port"] == web, out
        assert job["url"] == f"http://localhost:{web}"
        assert "on the person's computer" in out["stdout"] and "look_at_page can't reach" in out["stdout"]
        assert took < 8, f"waited {took:.1f}s although it was serving"
        assert _serving(web), "the server isn't really running on this computer"

        # check_job: new output only, from where the last check left off.
        first = execute_tool(pid, "check_job", {"job_id": job["job_id"]})
        assert first["ok"] and first["running"] is True and first["status"] == "serving"
        urllib.request.urlopen(f"http://127.0.0.1:{web}/hello.txt", timeout=2).read()
        time.sleep(0.3)
        newer = execute_tool(pid, "check_job", {"job_id": job["job_id"], "since": first["next_since"]})
        assert "GET /hello.txt" in newer["output"] and "Serving HTTP" not in newer["output"]
        listed = execute_tool(pid, "check_job", {})
        assert [j["job_id"] for j in listed["jobs"]] == [job["job_id"]] and listed["jobs"][0]["running"] is True

        # stop_job stops the server and the shell that started it; the port is free again.
        stopped = execute_tool(pid, "stop_job", {"job_id": job["job_id"]})
        assert stopped["ok"] and stopped["stopped"] is True, stopped
        assert not _serving(web)
        after = execute_tool(pid, "check_job", {"job_id": job["job_id"]})
        assert after["status"] == "stopped" and after["running"] is False
        again = execute_tool(pid, "stop_job", {"job_id": job["job_id"]})
        assert again["ok"] and again["stopped"] is False

        # A server that crashes right away says so, with its exit code and the reason.
        crash = execute_tool(pid, "run_terminal", {"command": "echo 'Error: Cannot find module vite' >&2; exit 3",
                                                   "background": True}, approve_dangerous=True)
        assert crash["ok"] is False and crash["job"]["status"] == "failed" and crash["job"]["exit_code"] == 3
        assert "Cannot find module vite" in crash["stdout"]

        assert execute_tool(pid, "check_job", {"job_id": "deadbeef"})["ok"] is False
        assert "isn't a job id" in execute_tool(pid, "stop_job", {"job_id": "nope"})["error"]

        # Disconnecting (Ctrl+C) stops what Saker started, so nothing keeps holding the port.
        again_web = execute_tool(pid, "run_terminal", {"command": f"{sys.executable} -u -m http.server {web} --bind 127.0.0.1",
                                                       "background": True}, approve_dangerous=True)
        assert again_web["job"]["status"] == "serving" and _serving(web)
        node.send_signal(signal.SIGINT)
        node.wait(timeout=10)
        for _ in range(30):
            if not _serving(web):
                break
            time.sleep(0.1)
        assert not _serving(web), "the server kept running after Saker Connect stopped"
        assert "Stopped 1 background job" in node.stdout.read()
    finally:
        if node.poll() is None:
            node.kill()
        server.should_exit = True


@needs_node
def test_read_only_folders_cant_start_jobs(tmp_path):
    bridge.use_memory_transport()
    headers = _auth_headers()
    code = client.post("/api/bridge/pair", headers=headers).json()["code"]
    folder = tmp_path / "docs"
    folder.mkdir()
    server, port = _server()
    node = subprocess.Popen(["node", str(SCRIPT), "--server", f"http://127.0.0.1:{port}", "--dir", str(folder), "--yes",
                             "--read-only", code], env={**os.environ, "HOME": str(tmp_path)}, stdout=subprocess.DEVNULL)
    try:
        project = None
        for _ in range(100):
            project = next((p for p in client.get("/api/projects", headers=headers).json() if p.get("local_path") == str(folder)), None)
            if project and client.get(f"/api/bridge/projects/{project['id']}/status", headers=headers).json().get("online"):
                break
            time.sleep(0.1)
        assert project
        out = execute_tool(uuid.UUID(project["id"]), "run_terminal", {"command": "sleep 30", "background": True},
                           approve_dangerous=True)
        assert out["ok"] is False and out["blocked"] is True and "read-only" in out["stderr"]
    finally:
        node.kill()
        server.should_exit = True


def test_an_older_saker_connect_gets_a_plain_way_forward(monkeypatch):
    def old_client(project_id, op, args, *, timeout=60):
        raise HTTPException(status_code=400, detail="Unknown request")

    monkeypatch.setattr(bridge, "call", old_client)
    with pytest.raises(local_jobs.LocalJobError) as err:
        local_jobs.start(uuid.uuid4(), "npm run dev")
    assert "latest Saker Connect" in str(err.value)
    assert "latest Saker Connect" in local_jobs.check(uuid.uuid4(), "3f9a1c2b")["error"]
    assert "latest Saker Connect" in local_jobs.stop(uuid.uuid4(), "3f9a1c2b")["error"]


def test_a_computer_that_stops_answering_keeps_the_job_id(monkeypatch):
    calls = []

    def flaky(project_id, op, args, *, timeout=60):
        calls.append(op)
        if op == "job_start":
            return {"job_id": "3f9a1c2b"}
        raise HTTPException(status_code=504, detail="Your computer didn't answer in time.")

    monkeypatch.setattr(bridge, "call", flaky)
    job = local_jobs.start(uuid.uuid4(), "npm run dev", wait_seconds=0.5)
    assert job["job_id"] == "3f9a1c2b" and job["status"] == "unknown" and "check_job" in job["message"]


def test_a_server_found_while_waiting_returns_at_once(monkeypatch):
    answers = iter([
        {"state": "running", "size": 10, "output": "> vite\n"},
        {"state": "running", "size": 60, "output": "  Local:   http://localhost:5173/\n"},
    ])

    def computer(project_id, op, args, *, timeout=60):
        if op == "job_start":
            return {"job_id": "0a1b2c3d"}
        return next(answers)

    monkeypatch.setattr(bridge, "call", computer)
    job = local_jobs.start(uuid.uuid4(), "npm run dev")
    assert job["status"] == "serving" and job["url"] == "http://localhost:5173" and job["where"] == "computer"
    assert "log" not in job, "nothing is written to the person's folder"
