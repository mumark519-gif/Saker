from __future__ import annotations

import logging
import re
import shlex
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
    ".venv/bin/python ",  # the project's own Python environment
    "venv/bin/python ",
    "go test",
    "cargo test",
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
    "git show",
    "git branch",
    # Read-only tools: they look, they don't change anything.
    "head",
    "tail",
    "wc ",
    "grep ",
    "rg ",
    "find ",
    "echo",
    "pwd",
    "which ",
    "sort ",
    "uniq ",
    "diff ",
    "stat ",
    "file ",
    "du ",
    "tree",
    "jq ",
    "sed -n ",
    "sleep ",
    "true",
    "nl ",
    "cut ",
    "tr ",
    "column ",
    "basename ",
    "dirname ",
    "realpath ",
    "readlink ",
    "printf ",
    "date",
    "whoami",
    "uname",
    "cd ",
    "git rev-parse",
    "git ls-files",
    "git blame",
    "node --version",
    "npm --version",
    "npm ls",
    "python --version",
    "python3 --version",
)

# Pieces of a command that could change things even after an allowed program name.
_RISKY_FLAGS = {"find": ("-exec", "-execdir", "-delete", "-ok", "-fprint")}
_SEPARATORS = {";", "&&", "||", "|", "&"}
_LOCAL_URL = re.compile(r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?(/|$)")


@dataclass
class ExecResult:
    ok: bool
    exit_code: int
    stdout: str
    stderr: str
    blocked: bool = False
    reason: str | None = None
    audited: dict[str, Any] | None = None
    timed_out: bool = False
    truncated: bool = False
    job: dict[str, Any] | None = None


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


def _segments(command: str) -> list[list[str]] | None:
    """Split a shell command into its simple commands (quotes respected). None when it can't be read safely."""
    if "`" in command or "$(" in command or "\n" in command.strip():
        return None
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=";&|<>")
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return None
    segments: list[list[str]] = [[]]
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in _SEPARATORS:
            segments.append([])
        elif tok in {">", ">>", "&>", "2>", "1>"} or tok.endswith(">"):
            # Only throwing output away is harmless; writing to a file needs a yes.
            target = tokens[i + 1] if i + 1 < len(tokens) else ""
            if target != "/dev/null":
                return None
            if segments[-1] and segments[-1][-1] in {"1", "2"}:
                segments[-1].pop()
            i += 1
        elif tok == ">&":
            target = tokens[i + 1] if i + 1 < len(tokens) else ""
            if target not in {"1", "2"}:
                return None
            if segments[-1] and segments[-1][-1] in {"1", "2"}:
                segments[-1].pop()
            i += 1
        elif tok == "<":
            i += 1  # reading a file in is fine
        else:
            segments[-1].append(tok)
        i += 1
    return [seg for seg in segments if seg]


def _segment_is_safe(words: list[str]) -> bool:
    program = words[0]
    line = " ".join(words).lower()
    if program == "curl":
        # Checking your own running app is fine; sending data or saving files is not.
        urls = [w for w in words[1:] if not w.startswith("-") and "://" in w]
        flags = [w for w in words[1:] if w.startswith("-")]
        writes = any(f in {"-X", "-d", "-F", "-T", "-O", "--data", "--data-raw", "--form", "--upload-file", "--request"}
                     or f.startswith(("--data", "-d")) for f in flags)
        saves = "-o" in words and words[words.index("-o") + 1:words.index("-o") + 2] != ["/dev/null"]
        return bool(urls) and all(_LOCAL_URL.match(u) for u in urls) and not writes and not saves
    if any(flag in words for flag in _RISKY_FLAGS.get(program, ())):
        return False
    if program == "sed" and any(w.startswith("-i") or w == "--in-place" for w in words):
        return False
    return any(line == p.strip() or line.startswith(p.strip() + " ") for p in ALLOW_PREFIXES)


def needs_approval(command: str) -> bool:
    """True unless every part of the command only runs project code or looks at things (like Claude's own rule)."""
    segments = _segments(" ".join(command.strip().split(" ")))
    if not segments:
        return True
    return not all(_segment_is_safe(seg) for seg in segments)


# Things that reach past Saker's own cloud computer: publishing, deploying, pushing, other servers.
OUTSIDE = re.compile(
    r"(^|[\s;&|(])(git\s+push|npm\s+publish|yarn\s+(npm\s+)?publish|pnpm\s+publish|twine\s+upload|cargo\s+publish|"
    r"gem\s+push|vercel|netlify\s+deploy|flyctl|fly\s+deploy|railway\s+(up|deploy)|heroku|firebase\s+deploy|"
    r"gcloud|aws\s|az\s|kubectl|helm\s|terraform\s+(apply|destroy)|pulumi\s+up|docker\s+push|"
    r"gh\s+(pr|release|repo|issue)\s+(create|merge|delete|close)|ssh\s|scp\s|rsync\s.*:|sftp\s)")
WIPE = re.compile(r"(^|[\s;&|])rm\s+(-[a-zA-Z]*\s+)*-[a-zA-Z]*[rR][a-zA-Z]*\s+(-[a-zA-Z]*\s+)*"
                  r"(/|~|\$HOME|\.|\.\.|\*|\./\*|/\*)(\s|;|&|$)")


def needs_approval_here(project_id, command: str) -> bool:
    """Like Claude Code on the web and Codex cloud: on Saker's own cloud computer (an isolated machine) commands just
    run, except ones that reach outside it (publish, deploy, push, other servers) or wipe the whole project. On the
    person's own computer (Saker Connect), and anywhere else, the careful rule applies."""
    from app.services import bridge, cloud_box

    if bridge.is_local(project_id) or not cloud_box.enabled():
        return needs_approval(command)
    return bool(OUTSIDE.search(command) or WIPE.search(command))


def run_command(
    project_id: uuid.UUID,
    command: str,
    *,
    approved: bool = False,
    background: bool = False,
) -> ExecResult:
    """Run one command for a project.

    Long output keeps its end and says how much was cut. A command that runs past its time limit is
    stopped, and what it printed until then still comes back. With ``background=True`` the command keeps
    running: on the cloud computer its output goes to a log under ``.saker/jobs``; on the person's own computer
    (Saker Connect, desktop app) the computer keeps it in memory (``local_jobs``).
    """
    settings = get_settings()
    from app.services import bridge, cloud_box
    from app.services.command_output import clip, timeout_note

    if bridge.is_local(project_id):
        # A folder on the person's computer: the same approval rule, then it runs there.
        if needs_approval(command) and not approved:
            return ExecResult(ok=False, exit_code=-1, stdout="", stderr="", blocked=True,
                              reason="Command requires explicit approval",
                              audited={"command": command, "needs_approval": True, "local": True})
        if background:
            from app.services import local_jobs

            try:
                job = local_jobs.start(project_id, command)
            except local_jobs.LocalJobError as exc:
                return ExecResult(ok=False, exit_code=-1, stdout="", stderr=str(exc), blocked=True, reason=str(exc))
            failed = job.get("status") == "failed"
            shown = job["message"] + (f"\n\nOutput so far:\n{job['output']}" if job.get("output") else "")
            return ExecResult(ok=not failed, exit_code=int(job.get("exit_code") or 0) if failed else 0,
                              stdout=shown, stderr="", job=job,
                              audited={"command": command, "local": True, "background": True,
                                       "job": job["job_id"], "status": job.get("status"), "port": job.get("port")})
        try:
            out = bridge.call(project_id, "exec", {"command": command, "timeout": 240}, timeout=bridge.EXEC_TIMEOUT)
        except HTTPException as exc:
            return ExecResult(ok=False, exit_code=-1, stdout="", stderr=str(exc.detail), blocked=True, reason=str(exc.detail))
        out = out or {}
        code = int(out.get("exit_code", -1))
        stdout, cut_out = clip(out.get("stdout"))
        stderr, cut_err = clip(out.get("stderr"))
        return ExecResult(ok=code == 0, exit_code=code, stdout=stdout, stderr=stderr, truncated=cut_out or cut_err,
                          timed_out=bool(out.get("timed_out")),
                          audited={"command": command, "local": True, "exit": code})

    if cloud_box.enabled():
        if needs_approval_here(project_id, command) and not approved:
            return ExecResult(ok=False, exit_code=-1, stdout="", stderr="", blocked=True,
                              reason="Command requires explicit approval",
                              audited={"command": command, "needs_approval": True})
        try:
            if background:
                job = cloud_box.start_background(project_id, command)
                failed = job.get("status") == "failed"
                shown = job["message"] + (f"\n\nOutput so far:\n{job['output']}" if job.get("output") else "")
                return ExecResult(ok=not failed, exit_code=int(job.get("exit_code") or 0) if failed else 0,
                                  stdout=shown, stderr="", job=job,
                                  audited={"command": command, "cloud": True, "background": True,
                                           "job": job["job_id"], "status": job.get("status"),
                                           "port": job.get("port"), "sandbox": job.get("sandbox_id")})
            out = cloud_box.run(project_id, command)
        except cloud_box.CloudBoxError as exc:
            return ExecResult(ok=False, exit_code=-1, stdout="", stderr=str(exc), blocked=True, reason=str(exc))
        return ExecResult(ok=out["ok"], exit_code=out["exit_code"], stdout=out["stdout"], stderr=out["stderr"],
                          timed_out=bool(out.get("timed_out")), truncated=bool(out.get("truncated")),
                          audited={"command": command, "cloud": True, "exit": out["exit_code"], "sandbox": out.get("sandbox_id"),
                                   "timeout": bool(out.get("timed_out"))})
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

    if background:
        return _no_background("this server runs each command in a one-off container")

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
        stdout, cut_out = clip(proc.stdout)
        stderr, cut_err = clip(proc.stderr)
        return ExecResult(
            ok=proc.returncode == 0,
            exit_code=proc.returncode,
            stdout=stdout,
            stderr=stderr,
            truncated=cut_out or cut_err,
            audited={"command": command, "docker": True, "exit": proc.returncode, "container": name},
        )
    except subprocess.TimeoutExpired as exc:
        # Kill timed-out container so it cannot continue on the host Docker daemon.
        try:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=15, check=False)
        except Exception:  # noqa: BLE001
            logger.exception("failed to kill timed-out sandbox %s", name)
        # Keep what the command printed before it was stopped: that's usually where the problem shows.
        stdout, cut_out = clip(exc.stdout)
        stderr, cut_err = clip(exc.stderr)
        note = timeout_note(settings.sandbox_timeout_seconds)
        return ExecResult(
            ok=False,
            exit_code=-1,
            stdout=stdout,
            stderr=f"{stderr}\n{note}" if stderr else note,
            blocked=False,
            timed_out=True,
            truncated=cut_out or cut_err,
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


def _no_background(why: str) -> ExecResult:
    reason = (f"Background commands need the cloud computer or your own computer, and {why}. Run it normally, "
              "or start it yourself in the terminal panel.")
    return ExecResult(ok=False, exit_code=-1, stdout="", stderr=reason, blocked=True, reason=reason)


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
