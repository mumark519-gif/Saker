"""Command output is cut from the front, with a note, and timed-out commands keep what they printed."""
from __future__ import annotations

import subprocess
import types
import uuid

from app.agent.tools import execute_tool, tool_specs
from app.config import get_settings
from app.services import sandbox
from app.services import sandbox_fleet as fleet
from app.services.command_output import OUTPUT_LIMIT, clip


def test_short_output_is_left_alone():
    assert clip("ok\n") == ("ok\n", False)
    assert clip(None) == ("", False)
    assert clip(b"bytes \xff") == ("bytes �", False)


def test_long_output_says_how_much_was_cut():
    text, cut = clip("a" * 10 + "b" * OUTPUT_LIMIT)
    assert cut and text == "[10 earlier characters cut; showing the last 20,000]\n" + "b" * OUTPUT_LIMIT


def _docker_ready(monkeypatch, tmp_path):
    settings = get_settings()
    monkeypatch.setattr(settings, "e2b_api_key", "")
    monkeypatch.setattr(settings, "sandbox_enabled", True)
    monkeypatch.setattr(settings, "workspace_root", str(tmp_path))
    monkeypatch.setattr(sandbox, "docker_available", lambda: True)


def test_docker_timeout_keeps_partial_output_and_removes_the_container(monkeypatch, tmp_path):
    _docker_ready(monkeypatch, tmp_path)
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[:2] == ["docker", "run"]:
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"), output="collected 12 items\n", stderr=b"slow test\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(sandbox.subprocess, "run", fake_run)
    result = sandbox.run_command(uuid.uuid4(), "pytest -q")
    assert result.timed_out and not result.ok and not result.blocked
    assert result.stdout == "collected 12 items\n"
    assert result.stderr.startswith("slow test\n") and "took too long" in result.stderr
    assert calls[-1][:3] == ["docker", "rm", "-f"]


def test_docker_output_is_marked_when_cut(monkeypatch, tmp_path):
    _docker_ready(monkeypatch, tmp_path)
    monkeypatch.setattr(sandbox.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "y" * (OUTPUT_LIMIT + 3), ""))
    result = sandbox.run_command(uuid.uuid4(), "pytest -q")
    assert result.ok and result.truncated and result.stdout.startswith("[3 earlier characters cut")


def test_background_is_refused_plainly_where_it_cannot_last(monkeypatch, tmp_path):
    _docker_ready(monkeypatch, tmp_path)
    result = sandbox.run_command(uuid.uuid4(), "npm run dev", approved=True, background=True)
    assert result.blocked and "cloud computer" in result.reason


def test_fleet_exec_keeps_partial_output_on_timeout(monkeypatch):
    inst = types.SimpleNamespace(user_id="u1", status="running", container_id="c1")
    monkeypatch.setattr(fleet, "get_instance", lambda sid: inst)
    monkeypatch.setattr(fleet, "docker_available", lambda: True)

    def slow(args, timeout=60):
        raise subprocess.TimeoutExpired(args, timeout, output="half done\n", stderr=None)

    monkeypatch.setattr(fleet, "_docker", slow)
    out = fleet.exec_in_sandbox("sbx", "make", user_id="u1", timeout=5)
    assert out["timed_out"] and out["stdout"] == "half done\n" and "after 5 seconds" in out["stderr"]


def test_run_terminal_tool_offers_background_and_reports_the_job(monkeypatch):
    spec = next(s for s in tool_specs() if s["name"] == "run_terminal")
    assert spec["parameters"]["properties"]["background"]["type"] == "boolean"
    seen = {}

    def fake_run(project_id, command, *, approved=False, background=False):
        seen.update(command=command, background=background)
        return sandbox.ExecResult(ok=True, exit_code=0, stdout="Started", stderr="",
                                  job={"job_id": "ab12", "log": ".saker/jobs/ab12.log", "pid_file": ".saker/jobs/ab12.pid",
                                       "sandbox_id": "sbx", "status": "serving", "running": True, "port": 5173,
                                       "url": "https://5173-sbx.e2b.app", "exit_code": None})

    monkeypatch.setattr("app.agent.tools.run_command", fake_run)
    out = execute_tool(uuid.uuid4(), "run_terminal", {"command": "npm run dev", "background": True, "approved": True})
    assert seen == {"command": "npm run dev", "background": True}
    # What the agent needs to act: the job, where it serves and its preview (stop it with stop_job, not the pid file).
    assert out["job"] == {"job_id": "ab12", "log": ".saker/jobs/ab12.log", "status": "serving", "running": True,
                          "port": 5173, "url": "https://5173-sbx.e2b.app"}
    assert out["timed_out"] is False and out["truncated"] is False
