from __future__ import annotations

import json
import logging
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from app.config import get_settings
from app.services.files import project_root

logger = logging.getLogger(__name__)

# Conservative allowlist for auto-approved commands. Others require approval.
ALLOW_PREFIXES = (
    "python ",
    "python3 ",
    "pytest",
    "npm test",
    "npm run test",
    "npm run build",
    "node ",
    "pip ",
    "pip3 ",
    "ls",
    "dir",
    "type ",
    "cat ",
    "git status",
    "git diff",
    "git log",
)


@dataclass
class ExecResult:
    ok: bool
    exit_code: int
    stdout: str
    stderr: str
    blocked: bool = False
    reason: str | None = None
    audited: dict[str, Any] | None = None


def docker_available() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        proc = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def needs_approval(command: str) -> bool:
    cmd = " ".join(command.strip().split())
    lower = cmd.lower()
    if any(ch in cmd for ch in [";", "&&", "||", "`", "$(", "|", ">", "<"]):
        return True
    return not any(lower == p.strip() or lower.startswith(p) for p in ALLOW_PREFIXES)


def run_command(
    project_id: uuid.UUID,
    command: str,
    *,
    approved: bool = False,
) -> ExecResult:
    settings = get_settings()
    from app.services import bridge, cloud_box

    if bridge.is_local(project_id):
        # A folder on the person's computer: the same approval rule, then it runs there.
        if needs_approval(command) and not approved:
            return ExecResult(ok=False, exit_code=-1, stdout="", stderr="", blocked=True,
                              reason="Command requires explicit approval",
                              audited={"command": command, "needs_approval": True, "local": True})
        try:
            out = bridge.call(project_id, "exec", {"command": command, "timeout": 240}, timeout=bridge.EXEC_TIMEOUT)
        except HTTPException as exc:
            return ExecResult(ok=False, exit_code=-1, stdout="", stderr=str(exc.detail), blocked=True, reason=str(exc.detail))
        out = out or {}
        code = int(out.get("exit_code", -1))
        return ExecResult(ok=code == 0, exit_code=code, stdout=str(out.get("stdout", "")), stderr=str(out.get("stderr", "")),
                          audited={"command": command, "local": True, "exit": code})

    if cloud_box.enabled():
        if needs_approval(command) and not approved:
            return ExecResult(ok=False, exit_code=-1, stdout="", stderr="", blocked=True,
                              reason="Command requires explicit approval",
                              audited={"command": command, "needs_approval": True})
        try:
            out = cloud_box.run(project_id, command)
        except cloud_box.CloudBoxError as exc:
            return ExecResult(ok=False, exit_code=-1, stdout="", stderr=str(exc), blocked=True, reason=str(exc))
        return ExecResult(ok=out["ok"], exit_code=out["exit_code"], stdout=out["stdout"], stderr=out["stderr"],
                          audited={"command": command, "cloud": True, "exit": out["exit_code"], "sandbox": out.get("sandbox_id")})
    if not settings.sandbox_enabled:
        return ExecResult(
            ok=False,
            exit_code=-1,
            stdout="",
            stderr="",
            blocked=True,
            reason="Sandbox disabled by configuration (SANDBOX_ENABLED=false)",
        )

    if needs_approval(command) and not approved:
        return ExecResult(
            ok=False,
            exit_code=-1,
            stdout="",
            stderr="",
            blocked=True,
            reason="Command requires explicit approval",
            audited={"command": command, "needs_approval": True},
        )

    if not docker_available():
        return ExecResult(
            ok=False,
            exit_code=-1,
            stdout="",
            stderr="",
            blocked=True,
            reason="Docker sandbox unavailable — production blocker; refusing host execution",
            audited={"command": command, "docker": False},
        )

    work = str(project_root(project_id))
    name = f"saker-run-{uuid.uuid4().hex[:10]}"
    # Network disabled; bind workspace; drop caps; memory/cpu limits. Named for cancel/kill.
    docker_cmd = [
        "docker",
        "run",
        "--name",
        name,
        "--rm",
        "--network",
        settings.sandbox_network,
        "--memory",
        settings.sandbox_memory,
        "--cpus",
        settings.sandbox_cpus,
        "--pids-limit",
        str(settings.sandbox_pids_limit),
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "--security-opt",
        "no-new-privileges",
        "--label",
        f"saker.project={project_id}",
        "--label",
        "saker.oneshot=1",
        "-v",
        f"{work}:/workspace:rw",
        "-w",
        "/workspace",
        settings.sandbox_image,
        "sh",
        "-lc",
        command,
    ]
    try:
        proc = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            timeout=settings.sandbox_timeout_seconds,
            check=False,
        )
        return ExecResult(
            ok=proc.returncode == 0,
            exit_code=proc.returncode,
            stdout=proc.stdout[-20_000:],
            stderr=proc.stderr[-20_000:],
            audited={"command": command, "docker": True, "exit": proc.returncode, "container": name},
        )
    except subprocess.TimeoutExpired:
        # Kill timed-out container so it cannot continue on the host Docker daemon.
        try:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=15, check=False)
        except Exception:  # noqa: BLE001
            logger.exception("failed to kill timed-out sandbox %s", name)
        return ExecResult(
            ok=False,
            exit_code=-1,
            stdout="",
            stderr="Sandbox timeout",
            blocked=False,
            audited={"command": command, "timeout": True, "container": name, "killed": True},
        )
    except OSError as exc:
        logger.exception("sandbox failed")
        return ExecResult(
            ok=False,
            exit_code=-1,
            stdout="",
            stderr=str(exc),
            blocked=True,
            reason="Sandbox execution failed",
        )


def sandbox_status() -> dict[str, Any]:
    settings = get_settings()
    from app.services import cloud_box

    if cloud_box.enabled():
        return {"enabled": True, "docker_available": False, "cloud": True, "image": settings.e2b_template or "base",
                "timeout_seconds": settings.cloud_command_timeout, "production_blocker": False,
                "message": "Commands run on a cloud computer for each project"}
    available = docker_available()
    return {
        "enabled": settings.sandbox_enabled,
        "docker_available": available,
        "image": settings.sandbox_image,
        "timeout_seconds": settings.sandbox_timeout_seconds,
        "production_blocker": settings.sandbox_enabled and not available,
        "message": (
            "Sandbox ready"
            if available and settings.sandbox_enabled
            else "Docker sandbox unavailable — commands will fail closed"
        ),
    }
