"""Bounded execution for managed Code workspaces.

Commands run with a disposable materialized workspace as their working directory,
without a shell or inherited secrets. This is process hardening, not an OS-level
container boundary.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from app.core.settings import settings
from app.models import AuditLogRecord
from app.services.code_workspace import SECRET_CONTENT, materialize_workspace

ALLOWED_EXECUTABLES = frozenset({"python", "python3", "pytest", "node", "npm", "git"})
GIT_READ_COMMANDS = frozenset({"status", "diff", "log", "show"})
MAX_ARGUMENTS = 32
MAX_OUTPUT = 200_000


def _docker_argv(directory: str, argv: list[str]) -> tuple[list[str], str]:
    """Run only the materialized project in a locked-down, networkless container."""
    if argv[0].casefold() not in {"python", "python3", "pytest"}:
        raise HTTPException(422, "The Docker Code sandbox currently supports Python test commands only")
    docker = shutil.which("docker")
    if not docker or not os.path.isabs(docker):
        raise HTTPException(503, "Docker sandbox is unavailable")
    image = settings.code_execution_image
    if not image or any(char.isspace() for char in image) or image.startswith("-"):
        raise HTTPException(503, "Docker sandbox image is invalid")
    name = f"falcon-code-{uuid4().hex}"
    command = [
        docker, "run", "--rm", "--pull=never", "--name", name,
        "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--pids-limit=64",
        "--memory=512m", "--cpus=1", "--user=65534:65534",
        "--tmpfs=/tmp:rw,noexec,nosuid,size=128m", "--workdir=/workspace",
        "--env=PYTHONIOENCODING=utf-8", "--env=PYTHONDONTWRITEBYTECODE=1",
        "--env=PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
        "--env=PYTEST_ADDOPTS=-p no:cacheprovider --basetemp=/tmp/falcon-pytest",
        f"--mount=type=bind,source={directory},target=/workspace,readonly",
        image, *(["python", "-I", "/opt/falcon/pytest_runner.py"]
                 if argv[0].casefold() == "pytest" else ["python"]), *argv[1:],
    ]
    return command, name


def _safe_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
    return SECRET_CONTENT.sub("[REDACTED]", text[:MAX_OUTPUT])


def _safe_output_with_flag(value: str | bytes | None) -> tuple[str, bool]:
    if value is None:
        return "", False
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
    return _safe_output(text), len(text) > MAX_OUTPUT


def _trusted_executable(name: str) -> tuple[str, str]:
    path_entries = [entry for entry in os.environ.get("PATH", "").split(os.pathsep) if entry and os.path.isabs(entry)]
    trusted_path = os.pathsep.join(path_entries)
    if name in {"python", "python3"}:
        resolved = sys.executable
    elif name == "pytest":
        sibling = Path(sys.executable).with_name("pytest.exe" if os.name == "nt" else "pytest")
        resolved = str(sibling) if sibling.is_file() else shutil.which(name, path=trusted_path)
    else:
        resolved = shutil.which(name, path=trusted_path)
    if not resolved or not os.path.isabs(resolved):
        raise HTTPException(503, f"Required executable is unavailable: {name}")
    return resolved, trusted_path


def _command_fingerprint(argv: list[str]) -> str:
    return hashlib.sha256(json.dumps(argv, separators=(",", ":")).encode("utf-8")).hexdigest()


def _audit(db, username: str, project_id: str, argv: list[str], status: str, exit_code: int | None) -> None:
    digest = _command_fingerprint(argv)
    db.add(AuditLogRecord(username=username, event="code.command.executed", details={
        "project_id": project_id, "command_sha256": digest, "executable": os.path.basename(argv[0]).casefold(),
        "status": status, "exit_code": exit_code,
    }))
    db.commit()


def _validate_arguments(executable: str, argv: list[str]) -> None:
    args = argv[1:]
    if executable in {"python", "python3"}:
        valid_module = args[:2] == ["-m", "pytest"]
        valid_script = bool(args) and args[0].endswith(".py") and not os.path.isabs(args[0]) and ".." not in args[0].split("/")
        if not (valid_module or valid_script) or any(arg in {"-c", "-i"} for arg in args):
            raise HTTPException(422, "Python may run a workspace script or pytest module only")
    elif executable == "node":
        if not args or not args[0].endswith((".js", ".mjs", ".cjs")) or os.path.isabs(args[0]) or ".." in args[0].replace("\\", "/").split("/"):
            raise HTTPException(422, "Node may run a workspace script only")
        if any(arg in {"-e", "--eval", "-p", "--print"} for arg in args):
            raise HTTPException(422, "Node evaluation flags are not permitted")
    elif executable == "npm":
        if not args or args[0] not in {"test", "run"}:
            raise HTTPException(422, "npm is limited to test or run scripts")
        if args[0] == "run" and (len(args) < 2 or args[1] not in {"build", "test", "lint", "typecheck"}):
            raise HTTPException(422, "npm run is limited to build, test, lint, or typecheck")


def execute_workspace_command(db, project_id: str, username: str, command: Sequence[str],
                              timeout_seconds: int = 30, deadline_at: datetime | None = None) -> dict:
    """Run one approved command and return bounded output and exit status."""
    if not settings.code_execution_enabled:
        raise HTTPException(503, "Code execution requires a separately isolated worker and is disabled here")
    if isinstance(command, (str, bytes)) or not command or len(command) > MAX_ARGUMENTS:
        raise HTTPException(422, "Command must be a non-empty argument list")
    argv = [str(arg) for arg in command]
    if any(not arg or len(arg) > 1000 or any(ord(char) < 32 for char in arg) for arg in argv):
        raise HTTPException(422, "Command arguments must be non-empty printable strings of at most 1,000 characters")
    executable = argv[0].casefold()
    if executable != os.path.basename(executable) or "/" in executable or "\\" in executable:
        raise HTTPException(422, "Executable paths are not permitted; use an allowlisted command name")
    if executable not in ALLOWED_EXECUTABLES:
        raise HTTPException(422, "Executable is not permitted in the Code sandbox")
    _validate_arguments(executable, argv)
    if executable == "git":
        git_subcommand = next((arg for arg in argv[1:] if not arg.startswith("-")), "")
        if git_subcommand not in GIT_READ_COMMANDS:
            raise HTTPException(422, "Only read-only Git inspection commands are permitted")
    if not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool) or not 1 <= timeout_seconds <= 120:
        raise HTTPException(422, "timeout_seconds must be between 1 and 120")
    if deadline_at is not None and not isinstance(deadline_at, datetime):
        raise HTTPException(422, "deadline_at must be a datetime")
    if deadline_at is not None and deadline_at.tzinfo is None:
        deadline_at = deadline_at.replace(tzinfo=timezone.utc)
    if settings.code_execution_backend != "docker" and not (
        settings.code_execution_backend == "local_test" and settings.env == "testing"
    ):
        raise HTTPException(503, "Code execution requires the Docker sandbox; local execution is test-only")
    def expired_result() -> dict:
        _audit(db, username, project_id, argv, "timeout", None)
        return {"status": "timeout", "exit_code": None, "stdout": "", "stderr": "",
                "stdout_truncated": False, "stderr_truncated": False,
                "executable": executable, "command_sha256": _command_fingerprint(argv)}

    if deadline_at is not None and deadline_at <= datetime.now(timezone.utc):
        return expired_result()
    directory = materialize_workspace(db, project_id, username)
    try:
        backend = settings.code_execution_backend
        container_name = None
        if backend == "docker":
            process_argv, container_name = _docker_argv(directory.name, argv)
            env = None  # Docker CLI may use host configuration; it is never mounted into the container.
        elif backend == "local_test" and settings.env == "testing":
            # pytest is launched through the trusted isolated Python runner,
            # not a PATH console script; do not require an unused executable.
            resolved_executable, trusted_path = _trusted_executable("python" if executable == "pytest" else executable)
            if executable == "git":
                subprocess.run([resolved_executable, "init", "--quiet"], cwd=directory.name,
                               env={"PATH": trusted_path}, shell=False, capture_output=True,
                               text=True, check=True, timeout=10)
            env = {"PATH": trusted_path, "PYTHONIOENCODING": "utf-8",
                   "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "TMP": directory.name,
                   "TEMP": directory.name}
            if os.name == "nt":
                for key in ("SystemRoot", "WINDIR"):
                    if os.environ.get(key):
                        env[key] = os.environ[key]
            if executable == "pytest":
                trusted_runner = Path(__file__).resolve().parents[2] / "infra" / "code-sandbox" / "pytest_runner.py"
                if not trusted_runner.is_file():
                    raise HTTPException(503, "Trusted pytest runner is unavailable")
                process_argv = [sys.executable, "-I", str(trusted_runner), *argv[1:]]
            else:
                process_argv = [resolved_executable, *argv[1:]]
        else:
            raise HTTPException(503, "Code execution requires the Docker sandbox; local execution is test-only")
        effective_timeout = float(timeout_seconds)
        if deadline_at is not None:
            remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
            if remaining <= 0:
                return expired_result()
            effective_timeout = min(effective_timeout, remaining)
        try:
            completed = subprocess.run(process_argv, cwd=directory.name, env=env, shell=False, capture_output=True,
                                       text=True, timeout=effective_timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            if container_name:
                subprocess.run([process_argv[0], "rm", "-f", container_name], shell=False,
                               capture_output=True, timeout=10, check=False)
            stdout, stdout_truncated = _safe_output_with_flag(exc.stdout)
            stderr, stderr_truncated = _safe_output_with_flag(exc.stderr)
            _audit(db, username, project_id, argv, "timeout", None)
            return {"status": "timeout", "exit_code": None, "stdout": stdout, "stderr": stderr,
                    "stdout_truncated": stdout_truncated, "stderr_truncated": stderr_truncated,
                    "executable": executable, "command_sha256": _command_fingerprint(argv)}
        _audit(db, username, project_id, argv, "completed", completed.returncode)
        stdout, stdout_truncated = _safe_output_with_flag(completed.stdout)
        stderr, stderr_truncated = _safe_output_with_flag(completed.stderr)
        return {"status": "completed", "exit_code": completed.returncode, "stdout": stdout,
                "stderr": stderr, "stdout_truncated": stdout_truncated, "stderr_truncated": stderr_truncated,
                "executable": executable,
                "command_sha256": _command_fingerprint(argv)}
    finally:
        directory.cleanup()
