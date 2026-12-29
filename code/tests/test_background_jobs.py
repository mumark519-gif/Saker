"""Background jobs on the cloud computer (dev servers, watchers) report what really happened.

The stand-in for E2B here runs every command in a real local shell, so the start script (own process group, pid and
exit files), the probe, port detection and stopping are all exercised for real: a real HTTP server is started,
found on its port and stopped with everything it started.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import types
import uuid

import pytest

from app.agent.tools import execute_tool, tool_specs
from app.config import get_settings
from app.services import cloud_box, sandbox
from app.services import files as file_service

pytestmark = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("setsid"), reason="needs a POSIX shell")


class ShellExit(Exception):
    def __init__(self, stdout, stderr, exit_code):
        super().__init__(f"exit {exit_code}")
        self.stdout, self.stderr, self.exit_code = stdout, stderr, exit_code


class ShellBox:
    """Like an E2B sandbox, but its commands run in a real shell on this machine."""

    instances: dict[str, "ShellBox"] = {}

    def __init__(self, root: str):
        self.sandbox_id = f"sbx_{uuid.uuid4().hex[:6]}"
        self.root = root
        self.started: list[subprocess.Popen] = []
        self.killed = False
        box = self

        class Files:
            def write(self, path, data):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as fh:
                    fh.write(data)

            def remove(self, path):
                os.remove(path)

        class Commands:
            def run(self, cmd, cwd=None, timeout=None, on_stdout=None, on_stderr=None, background=False):
                os.makedirs(box.root, exist_ok=True)
                if background:
                    proc = subprocess.Popen(["sh", "-c", cmd], cwd=cwd or box.root,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    box.started.append(proc)
                    return types.SimpleNamespace(pid=proc.pid)
                done = subprocess.run(["sh", "-c", cmd], cwd=cwd or box.root, capture_output=True, text=True,
                                      timeout=timeout or 60)
                if done.returncode:
                    raise ShellExit(done.stdout, done.stderr, done.returncode)
                return types.SimpleNamespace(stdout=done.stdout, stderr=done.stderr, exit_code=0)

        self.files, self.commands = Files(), Commands()
        ShellBox.instances[self.sandbox_id] = self

    def set_timeout(self, seconds):
        pass

    def get_host(self, port):
        return f"{port}-{self.sandbox_id}.e2b.app"


@pytest.fixture
def shell_cloud(monkeypatch, tmp_path):
    settings = get_settings()
    root = str(tmp_path / "box" / "project")
    monkeypatch.setattr(settings, "e2b_api_key", "e2b_test")
    monkeypatch.setattr(settings, "workspace_root", str(tmp_path / "workspaces"))
    monkeypatch.setattr(cloud_box, "PROJECT_DIR", root)

    class Sandbox:
        @staticmethod
        def create(**kwargs):
            return ShellBox(root)

        @staticmethod
        def connect(sandbox_id, api_key=None):
            box = ShellBox.instances.get(sandbox_id)
            if box is None or box.killed:
                raise RuntimeError("not found")
            return box

        @staticmethod
        def kill(sandbox_id, api_key=None):
            ShellBox.instances[sandbox_id].killed = True

    fake = types.SimpleNamespace(Sandbox=Sandbox, CommandExitException=ShellExit, TimeoutException=TimeoutError)
    monkeypatch.setattr(cloud_box, "_sdk", lambda: fake)
    ShellBox.instances.clear()
    yield root
    for project in _projects:  # never leave a test server running
        for job_id in cloud_box.jobs(project):
            try:
                cloud_box.stop_job(project, job_id)
            except Exception:  # noqa: BLE001
                pass
    _projects.clear()
    for box in ShellBox.instances.values():
        for proc in box.started:
            proc.kill()


_projects: list[uuid.UUID] = []


def _project() -> uuid.UUID:
    pid = uuid.uuid4()
    _projects.append(pid)
    file_service.write_file(pid, "README.md", "# demo\n")
    return pid


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _alive(pattern: str) -> bool:
    return subprocess.run(["pgrep", "-f", pattern], capture_output=True).returncode == 0


def test_a_dev_server_is_found_on_its_port_with_a_preview_link_and_stops_with_everything_it_started(shell_cloud):
    pid = _project()
    port = _free_port()
    # Like `npm run dev`: a parent that starts the real server as a child process.
    command = f"sh -c '{sys.executable} -u -m http.server {port} --bind 0.0.0.0 --directory .' ; true"
    started = time.monotonic()
    result = sandbox.run_command(pid, command, approved=True, background=True)
    took = time.monotonic() - started

    assert result.ok and not result.blocked
    job = result.job
    assert job["status"] == "serving" and job["running"] is True and job["port"] == port
    assert job["url"] == f"https://{port}-{next(iter(ShellBox.instances))}.e2b.app"
    assert f"serving on port {port}" in result.stdout and "Preview:" in result.stdout
    assert took < 8, "returns as soon as the server says where it listens, not after the full wait"
    assert _alive(f"http.server {port}")

    # The tool the agent gets shows the same facts.
    checked = execute_tool(pid, "check_job", {"job_id": job["job_id"]})
    assert checked["ok"] and checked["status"] == "serving" and checked["port"] == port
    assert "Serving HTTP" in checked["output"]
    assert checked["next_since"] > 0

    # Nothing new since the last look: no output repeated.
    again = execute_tool(pid, "check_job", {"job_id": job["job_id"], "since": checked["next_since"]})
    assert again["output"] == "" and again["status"] == "serving" and again["port"] == port  # port remembered

    listed = execute_tool(pid, "check_job", {})
    assert listed["ok"] and [j["job_id"] for j in listed["jobs"]] == [job["job_id"]]
    assert listed["jobs"][0]["running"] is True and "1 running" in listed["message"]

    stopped = execute_tool(pid, "stop_job", {"job_id": job["job_id"]})
    assert stopped["ok"] and stopped["stopped"] is True
    for _ in range(20):
        if not _alive(f"http.server {port}"):
            break
        time.sleep(0.1)
    assert not _alive(f"http.server {port}"), "the child server stops too, not just the shell that started it"

    after = execute_tool(pid, "check_job", {"job_id": job["job_id"]})
    assert after["running"] is False and after["status"] == "stopped" and "was stopped" in after["message"]
    assert execute_tool(pid, "stop_job", {"job_id": job["job_id"]})["stopped"] is False  # already ended


def test_a_server_that_crashes_on_start_is_reported_as_failed_with_its_error(shell_cloud):
    pid = _project()
    command = "echo 'Starting dev server...'; echo \"Error: Cannot find module 'vite'\" >&2; exit 1"
    started = time.monotonic()
    result = sandbox.run_command(pid, command, approved=True, background=True)

    assert time.monotonic() - started < 8
    assert not result.ok and result.exit_code == 1 and not result.blocked
    assert result.job["status"] == "failed" and result.job["running"] is False and result.job["exit_code"] == 1
    assert "stopped right after starting with exit code 1" in result.stdout
    assert "Cannot find module 'vite'" in result.stdout  # the error itself, without a separate tail
    out = execute_tool(pid, "run_terminal", {"command": command, "approved": True, "background": True})
    assert out["ok"] is False and out["job"]["status"] == "failed" and out["exit_code"] == 1


def test_a_server_that_only_listens_inside_the_computer_is_flagged(shell_cloud):
    pid = _project()
    command = ("echo '  VITE v6.0.0  ready in 312 ms'; echo '  ->  Local:   http://localhost:5173/'; "
               "echo '  ->  Network: use --host to expose'; exec sleep 600 # saker-test-vite")
    result = sandbox.run_command(pid, command, approved=True, background=True)
    job = result.job
    assert result.ok and job["running"] and job["port"] == 5173
    assert job["status"] == "running" and "url" not in job  # a link that can't open isn't offered
    assert "0.0.0.0" in result.stdout and "--host" in result.stdout
    assert execute_tool(pid, "stop_job", {"job_id": job["job_id"]})["stopped"] is True


def test_a_slow_start_says_it_is_still_starting_and_new_output_shows_up_later(shell_cloud, monkeypatch):
    monkeypatch.setattr(cloud_box, "START_WAIT_SECONDS", 0.6)
    pid = _project()
    port = _free_port()
    command = f"echo 'compiling...'; sleep 1.5; echo 'Listening on port {port}'; exec sleep 600 # saker-test-slow"
    result = sandbox.run_command(pid, command, approved=True, background=True)
    job = result.job
    assert result.ok and job["status"] == "running" and "hasn't said it's ready yet" in result.stdout
    assert "compiling..." in result.stdout

    first = execute_tool(pid, "check_job", {"job_id": job["job_id"]})
    for _ in range(30):
        if first["status"] == "serving":
            break
        time.sleep(0.1)
        first = execute_tool(pid, "check_job", {"job_id": job["job_id"]})
    assert first["status"] == "serving" and first["port"] == port
    later = execute_tool(pid, "check_job", {"job_id": job["job_id"], "since": first["next_since"]})
    assert later["output"] == ""
    execute_tool(pid, "stop_job", {"job_id": job["job_id"]})


def test_a_job_that_finishes_on_its_own_is_finished_not_failed(shell_cloud):
    pid = _project()
    result = sandbox.run_command(pid, "echo built > out.txt; echo done", approved=True, background=True)
    assert result.ok and result.job["status"] == "finished" and result.job["exit_code"] == 0


def test_bad_ids_unknown_jobs_and_a_stopped_computer_get_plain_answers(shell_cloud):
    pid = _project()
    off = execute_tool(pid, "check_job", {})
    assert off["ok"] and off["jobs"] == [] and "cloud computer is off" in off["message"]
    assert "isn't a job id" in execute_tool(pid, "check_job", {"job_id": "../../etc"})["error"]
    assert "isn't a job id" in execute_tool(pid, "stop_job", {"job_id": "x; rm -rf /"})["error"]
    sandbox.run_command(pid, "ls", approved=True)
    assert execute_tool(pid, "check_job", {})["message"] == "No background jobs on this computer yet."
    missing = execute_tool(pid, "check_job", {"job_id": "0badc0de"})
    assert missing["ok"] is False and "no job 0badc0de" in missing["error"]
    assert execute_tool(pid, "stop_job", {"job_id": "0badc0de"})["ok"] is False

    cloud_box.stop(pid)
    gone = execute_tool(pid, "check_job", {"job_id": "0badc0de"})
    assert gone["ok"] is False and gone["status"] == "computer_stopped" and "background=true" in gone["message"]
    assert execute_tool(pid, "stop_job", {"job_id": "0badc0de"})["stopped"] is False


def test_job_tools_are_offered_only_with_a_cloud_computer(shell_cloud, monkeypatch):
    names = {s["name"] for s in tool_specs()}
    assert {"check_job", "stop_job"} <= names
    monkeypatch.setattr(get_settings(), "e2b_api_key", "")
    names = {s["name"] for s in tool_specs()}
    assert "check_job" not in names and "stop_job" not in names
    pid = _project()
    assert "cloud computer" in execute_tool(pid, "check_job", {"job_id": "0badc0de"})["error"]


def test_ports_are_read_from_what_common_servers_print():
    seen = cloud_box._ports_in
    assert seen("  ➜  Local:   http://localhost:5173/") == [5173]
    assert seen("INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)") == [8000]
    assert seen("Serving HTTP on :: port 8080 (http://[::]:8080/) ...") == [8080]
    assert seen("   - Local:        http://localhost:3000") == [3000]
    assert seen("Server listening on port 4000") == [4000]
    assert seen("Listening on :9090") == [9090]
    assert seen(" * Running on http://127.0.0.1:5000") == [5000]
    assert seen("compiled successfully in 1.2s") == []
