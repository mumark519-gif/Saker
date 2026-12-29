"""Saker Code's cloud computer per project, with a stand-in for E2B."""
from __future__ import annotations

import threading
import time
import types
import uuid

import pytest

from app.config import get_settings
from app.services import cloud_box, pty_sessions, sandbox
from app.services import files as file_service


class FakeExit(Exception):
    def __init__(self, stdout, stderr, exit_code):
        super().__init__("exit")
        self.stdout, self.stderr, self.exit_code = stdout, stderr, exit_code


class FakeBox:
    instances: dict[str, "FakeBox"] = {}

    def __init__(self):
        self.sandbox_id = f"sbx_{uuid.uuid4().hex[:6]}"
        self.written: dict[str, bytes] = {}
        self.removed: list[str] = []
        self.commands_run: list[tuple[str, str]] = []
        self.timeout = None
        self.killed = False
        self.closed = threading.Event()
        box = self

        class Files:
            def write(self, path, data):
                box.written[path] = data

            def remove(self, path):
                box.removed.append(path)
                box.written.pop(path, None)

        class Commands:
            def run(self, cmd, cwd=None, timeout=None, on_stdout=None, on_stderr=None, background=False):
                box.commands_run.append((cmd, cwd))
                box.last_run = {"timeout": timeout, "background": background}
                if background:
                    return types.SimpleNamespace(pid=4242)
                if cmd == "false":
                    raise FakeExit("", "boom", 1)
                if cmd == "slow":  # prints a little, then runs past its time limit
                    on_stdout("building...\n")
                    on_stdout("step 1 of 3 done\n")
                    on_stderr("warning: cache miss\n")
                    raise TimeoutError("timed out")
                if cmd == "loud":
                    return types.SimpleNamespace(stdout="x" * 25_000 + "THE END", stderr="", exit_code=0)
                return types.SimpleNamespace(stdout=f"ran {cmd}", stderr="", exit_code=0)

        class Pty:
            def __init__(self):
                self.sent, self.sizes = [], []

            def create(self, size, cwd=None, timeout=None):
                def wait(on_pty):
                    on_pty(b"$ ")
                    box.closed.wait(5)  # a real shell runs until it's closed
                return types.SimpleNamespace(pid=7, wait=wait)

            def send_stdin(self, pid, data):
                self.sent.append(data)

            def resize(self, pid, size):
                self.sizes.append(size)

            def kill(self, pid):
                box.killed = True
                box.closed.set()

        self.files, self.commands, self.pty = Files(), Commands(), Pty()
        FakeBox.instances[self.sandbox_id] = self

    def set_timeout(self, seconds):
        self.timeout = seconds

    def get_host(self, port):
        return f"{port}-{self.sandbox_id}.e2b.app"


class FakeSandbox:
    created = 0

    @staticmethod
    def create(template=None, timeout=None, metadata=None, api_key=None):
        FakeSandbox.created += 1
        box = FakeBox()
        box.timeout = timeout
        return box

    @staticmethod
    def connect(sandbox_id, api_key=None):
        if sandbox_id not in FakeBox.instances or FakeBox.instances[sandbox_id].killed:
            raise RuntimeError("not found")
        return FakeBox.instances[sandbox_id]

    @staticmethod
    def kill(sandbox_id, api_key=None):
        FakeBox.instances[sandbox_id].killed = True


@pytest.fixture
def cloud(monkeypatch, tmp_path):
    settings = get_settings()
    monkeypatch.setattr(settings, "e2b_api_key", "e2b_test")
    monkeypatch.setattr(settings, "workspace_root", str(tmp_path))
    fake = types.SimpleNamespace(Sandbox=FakeSandbox, CommandExitException=FakeExit, TimeoutException=TimeoutError,
                                 PtySize=lambda rows, cols: (rows, cols))
    monkeypatch.setattr(cloud_box, "_sdk", lambda: fake)
    FakeBox.instances.clear()
    FakeSandbox.created = 0
    return fake


def _project_with_files() -> uuid.UUID:
    pid = uuid.uuid4()
    file_service.write_file(pid, "app.py", "print('hi')\n")
    file_service.write_file(pid, "README.md", "# hi\n")
    return pid


def test_commands_run_on_the_cloud_computer_and_only_changed_files_are_sent(cloud):
    pid = _project_with_files()
    result = sandbox.run_command(pid, "python app.py")
    assert result.ok and result.stdout == "ran python app.py" and result.audited["cloud"] is True
    box = next(iter(FakeBox.instances.values()))
    assert set(box.written) == {f"{cloud_box.PROJECT_DIR}/app.py", f"{cloud_box.PROJECT_DIR}/README.md"}
    assert box.commands_run[-1] == ("python app.py", cloud_box.PROJECT_DIR)

    box.written.clear()
    file_service.write_file(pid, "app.py", "print('changed')\n")
    (file_service.project_root(pid) / "README.md").unlink()
    sandbox.run_command(pid, "python app.py")
    assert set(box.written) == {f"{cloud_box.PROJECT_DIR}/app.py"}  # unchanged files aren't resent
    assert box.removed == [f"{cloud_box.PROJECT_DIR}/README.md"]
    assert FakeSandbox.created == 1  # the same computer is reused


def test_failed_commands_report_exit_code_and_risky_ones_still_need_approval(cloud):
    pid = _project_with_files()
    failed = sandbox.run_command(pid, "false", approved=True)
    assert not failed.ok and failed.exit_code == 1 and failed.stderr == "boom"
    risky = sandbox.run_command(pid, "rm -rf / && echo done")
    assert risky.blocked and risky.reason == "Command requires explicit approval"


def test_a_stopped_computer_is_replaced_on_the_next_command(cloud):
    pid = _project_with_files()
    sandbox.run_command(pid, "python app.py")
    assert cloud_box.stop(pid) is True
    sandbox.run_command(pid, "python app.py")
    assert FakeSandbox.created == 2


def test_preview_link_and_status(cloud):
    pid = _project_with_files()
    with pytest.raises(cloud_box.CloudBoxError):
        cloud_box.preview_url(pid, 3000)  # nothing running yet
    sandbox.run_command(pid, "python app.py")
    url = cloud_box.preview_url(pid, 3000)
    assert url.startswith("https://3000-sbx_") and url.endswith(".e2b.app")
    assert cloud_box.status(pid)["running"] is True


def test_terminal_is_a_shell_on_the_cloud_computer(cloud):
    pid = _project_with_files()
    session = pty_sessions.create_session(user_id=uuid.uuid4(), project_id=pid, cols=100, rows=30)
    assert session.mode == "cloud" and session.cwd == cloud_box.PROJECT_DIR
    seen = []
    time.sleep(0.05)  # let the prompt arrive
    pty_sessions.subscribe(session.id, seen.append)
    assert seen and seen[0].startswith(b"$ ")  # the prompt was replayed from scrollback
    pty_sessions.write_stdin(session.id, b"ls\n")
    pty_sessions.resize(session.id, 120, 40)
    box = next(iter(FakeBox.instances.values()))
    assert box.pty.sent == [b"ls\n"] and box.pty.sizes == [(40, 120)]
    pty_sessions.close_session(session.id)
    assert box.killed


def test_without_a_key_nothing_changes(monkeypatch):
    monkeypatch.setattr(get_settings(), "e2b_api_key", "")
    assert cloud_box.enabled() is False
    assert sandbox.sandbox_status().get("cloud") is None


def test_preview_links_open_in_a_browser_without_e2b_access_header(cloud, monkeypatch):
    """New E2B sandboxes lock their URLs ("Missing traffic access token"); Saker asks for open previews."""
    seen: dict = {}

    def create(**kwargs):
        seen.update(kwargs)
        return FakeBox()

    monkeypatch.setattr(FakeSandbox, "create", staticmethod(create))
    pid = _project_with_files()
    sandbox.run_command(pid, "ls")
    assert seen["network"] == {"allow_public_traffic": True}


def test_a_locked_preview_is_opened_with_its_token_and_error_pages_dont_count(cloud, monkeypatch):
    from app.services import page_look

    pid = _project_with_files()
    sandbox.run_command(pid, "ls")
    box = next(iter(FakeBox.instances.values()))
    box.traffic_access_token = "tok_123"
    calls: list = []

    def look(url, **kwargs):
        calls.append((url, kwargs))
        return {"status": 403, "title": "", "text": "MISSING TRAFFIC ACCESS TOKEN", "console": [], "failed": []}

    monkeypatch.setattr(page_look, "available", lambda: True)
    monkeypatch.setattr(page_look, "look", look)
    out = cloud_box.look_at_page(pid, port=3000)
    assert calls[0][0] == f"https://3000-{box.sandbox_id}.e2b.app/"
    assert calls[0][1]["headers"] == {"e2b-traffic-access-token": "tok_123"}
    assert out["ok"] is False and "403" in out["error"]


def test_a_command_that_runs_too_long_keeps_what_it_printed(cloud):
    pid = _project_with_files()
    result = sandbox.run_command(pid, "slow", approved=True)
    assert not result.ok and result.timed_out and not result.blocked
    assert result.stdout == "building...\nstep 1 of 3 done\n"  # used to be thrown away
    assert result.stderr.startswith("warning: cache miss\n") and "took too long" in result.stderr
    assert "background=true" in result.stderr


def test_long_output_keeps_the_end_and_says_it_was_cut(cloud):
    pid = _project_with_files()
    result = sandbox.run_command(pid, "loud", approved=True)
    assert result.ok and result.truncated
    assert result.stdout.startswith("[5,007 earlier characters cut; showing the last 20,000]\n")
    assert result.stdout.endswith("THE END")


def test_a_dev_server_can_run_in_the_background_with_a_log(cloud, monkeypatch):
    monkeypatch.setattr(cloud_box, "START_WAIT_SECONDS", 0)
    pid = _project_with_files()
    result = sandbox.run_command(pid, "npm run dev", approved=True, background=True)
    assert result.ok and result.job and result.job["log"].startswith(".saker/jobs/")
    box = next(iter(FakeBox.instances.values()))
    started, cwd = next(c for c in box.commands_run if "npm run dev" in c[0])
    assert cwd == cloud_box.PROJECT_DIR
    assert "'npm run dev'" in started and result.job["log"] in started and result.job["pid_file"] in started
    assert result.job["exit_file"] in started and "setsid -w" in started  # own process group, exit code kept
    assert result.job["job_id"] in result.stdout and "check_job" in result.stdout
    assert cloud_box.jobs(pid)[result.job["job_id"]]["command"] == "npm run dev"


def test_background_commands_still_need_approval_when_risky(cloud):
    pid = _project_with_files()
    result = sandbox.run_command(pid, "git push origin main && npm start", background=True)
    assert result.blocked and result.reason == "Command requires explicit approval"


def test_look_can_wait_for_text_and_says_when_it_never_showed(cloud, monkeypatch):
    from app.services import page_look

    pid = _project_with_files()
    sandbox.run_command(pid, "ls")
    calls: list = []

    def look(url, **kwargs):
        calls.append(kwargs)
        out = {"status": 200, "title": "Orders", "text": "Loading...", "console": [], "failed": []}
        if kwargs.get("wait_for"):  # like the real look, it only reports a wait it was asked for
            out["waited_for"] = {"text": kwargs["wait_for"], "found": False, "seconds": 15}
        return out

    monkeypatch.setattr(page_look, "available", lambda: True)
    monkeypatch.setattr(page_look, "look", look)
    out = cloud_box.look_at_page(pid, port=3000, wait_for="  Total: $42  ")
    assert calls[0]["wait_for"] == "Total: $42"
    assert out["ok"] and out["waited_for"]["found"] is False
    assert 'Waited 15 seconds for "Total: $42"' in out["note"]

    calls.clear()
    out = cloud_box.look_at_page(pid, port=3000)
    assert calls[0]["wait_for"] is None and "note" not in out and "waited_for" not in out


def test_look_on_the_cloud_computer_passes_the_text_to_wait_for(cloud, monkeypatch):
    import json

    from app.services import page_look

    pid = _project_with_files()
    sandbox.run_command(pid, "ls")
    box = next(iter(FakeBox.instances.values()))
    ran: list = []
    report = {"status": 200, "title": "Orders", "text": "Total: $42", "console": [], "failed": [],
              "waited_for": {"text": "Total: $42", "found": True}}

    def run(cmd, cwd=None, timeout=None, **kwargs):
        ran.append(cmd)
        return types.SimpleNamespace(stdout="SAKER_LOOK" + json.dumps(report) + "\n", stderr="", exit_code=0)

    monkeypatch.setattr(page_look, "available", lambda: False)
    monkeypatch.setattr(box.commands, "run", run)
    out = cloud_box.look_at_page(pid, port=3000, wait_for="Total: $42")
    assert ran[-1].endswith(" 0 0 'Total: $42'")
    assert out["ok"] and out["waited_for"] == {"text": "Total: $42", "found": True} and "note" not in out
