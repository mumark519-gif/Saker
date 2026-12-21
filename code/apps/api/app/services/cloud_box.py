"""A cloud computer per project, on E2B.

Saker Code's agents and terminal need somewhere to run commands, tests and dev
servers that is isolated from this API host. When ``E2B_API_KEY`` is set, each
project gets its own E2B sandbox (a small Linux VM):

- the project's files are copied in before each command (only what changed);
- commands run there with a time limit, and the output comes back;
- the terminal panel is a real shell on that machine;
- an app the agent starts on a port gets a public preview link.

A sandbox shuts itself down after ``E2B_IDLE_SECONDS`` without use, so an idle
project costs nothing. The next command starts a fresh one.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shlex
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from app.config import get_settings
from app.db import SessionLocal
from app.services import environments
from app.services.files import project_root

logger = logging.getLogger(__name__)

PROJECT_DIR = "/home/user/project"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".saker"}
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES = 3000
OUTPUT_LIMIT = 20_000
JOBS_DIR = ".saker/jobs"  # background command logs, relative to the project folder (never synced back)

_lock = threading.Lock()


class CloudBoxError(RuntimeError):
    """Something went wrong talking to the cloud computer; the message is safe to show."""


def enabled() -> bool:
    return bool(get_settings().e2b_api_key.strip())


def _sdk():
    import e2b

    return e2b


def _state_path() -> Path:
    root = Path(get_settings().workspace_root)
    root.mkdir(parents=True, exist_ok=True)
    return root / ".cloud_boxes.json"


def _load() -> dict[str, Any]:
    try:
        return json.loads(_state_path().read_text())
    except (OSError, ValueError):
        return {}


def _save(state: dict[str, Any]) -> None:
    path = _state_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, path)


def _open(project_id: uuid.UUID | str, *, create: bool = True):
    """Reconnect to the project's sandbox, or start a new one."""
    settings = get_settings()
    e2b = _sdk()
    key = str(project_id)
    with _lock:
        state = _load()
        entry = state.get(key)
        env = _environment(project_id)
        wanted = environments.fingerprint(env)
        if entry and entry.get("env") not in (None, wanted):
            # The project switched environment (or it changed): start a fresh computer that matches.
            try:
                e2b.Sandbox.kill(entry["sandbox_id"], api_key=settings.e2b_api_key)
            except Exception:  # noqa: BLE001 - already gone
                pass
            state.pop(key, None)
            _save(state)
            entry = None
        if entry:
            try:
                box = e2b.Sandbox.connect(entry["sandbox_id"], api_key=settings.e2b_api_key)
                box.set_timeout(settings.e2b_idle_seconds)
                _meter(project_id, entry, state)
                return box, entry
            except Exception as exc:  # noqa: BLE001 - expired or gone: start fresh
                logger.info("cloud box %s for %s is gone (%s)", entry.get("sandbox_id"), key, type(exc).__name__)
                state.pop(key, None)
                _save(state)
        if not create:
            raise CloudBoxError("This project's cloud computer isn't running. Run a command to start it.")
        create_args = dict(
            template=settings.e2b_template or None, timeout=settings.e2b_idle_seconds,
            metadata={"saker_project": key, "saker_environment": str(env.get("id"))}, api_key=settings.e2b_api_key,
            envs=dict(env.get("env") or {}),
        )
        # Preview links must open in the person's browser, which can't send E2B's access header.
        # Newer E2B accounts lock sandbox URLs by default ("Missing traffic access token"), so open them.
        create_args["network"] = {"allow_public_traffic": True}
        if env.get("network") == "off":
            create_args["allow_internet_access"] = False
        try:
            box = e2b.Sandbox.create(**create_args)
        except TypeError:  # an older SDK without these options
            create_args.pop("allow_internet_access", None)
            create_args.pop("network", None)
            create_args.pop("envs", None)
            try:
                box = e2b.Sandbox.create(**create_args)
            except Exception as exc:  # noqa: BLE001
                logger.warning("cloud box start failed for %s: %s", key, type(exc).__name__)
                raise CloudBoxError("Couldn't start a cloud computer. Try again in a moment.") from exc
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud box start failed for %s: %s", key, type(exc).__name__)
            raise CloudBoxError("Couldn't start a cloud computer. Try again in a moment.") from exc
        entry = {"sandbox_id": box.sandbox_id, "public": True, "synced": {}, "env": wanted, "setup_pending": bool((env.get("setup") or "").strip())}
        state[key] = entry
        _meter(project_id, entry, state)
        return box, entry


def _meter(project_id: uuid.UUID | str, entry: dict[str, Any], state: dict[str, Any]) -> None:
    """Count the cloud computer's time toward its owner's plan limits, like model use.

    Each use keeps the computer alive for the idle window, so that window is what's counted, minus any part
    already counted. Saves the state. Never stops the work: a failure to count is only logged.
    """
    settings = get_settings()
    now = time.time()
    window = max(60, int(settings.e2b_idle_seconds))
    paid_until = float(entry.get("paid_until") or 0)
    seconds = max(0.0, (now + window) - max(paid_until, now))
    entry["paid_until"] = now + window
    _save(state)
    credits = int(round(seconds * max(0, settings.compute_credits_per_hour) / 3600))
    if credits <= 0:
        return
    try:
        from app import db as app_db
        from app.models import Project, User
        from app.services import usage_limits

        with app_db.SessionLocal() as db:
            project = db.get(Project, uuid.UUID(str(project_id)))
            user = db.get(User, project.owner_id) if project else None
            if user is not None:
                usage_limits.record(
                    db, user, credits, kind="usage", idempotency_key=f"compute:{project_id}:{int(now)}",
                    meta={"compute": "cloud_computer", "seconds": int(seconds), "project_id": str(project_id)})
    except Exception as exc:  # noqa: BLE001 - counting must never break the person's work
        logger.warning("couldn't count cloud computer time for %s: %s", project_id, type(exc).__name__)


def _environment(project_id) -> dict:
    try:
        with SessionLocal() as db:
            return environments.for_project(db, project_id)
    except Exception:  # noqa: BLE001 - fall back to the default computer
        return environments.DEFAULT


def setup_once(project_id, box, entry: dict) -> str | None:
    """Run the environment's setup script the first time the computer is used. Returns its output on failure."""
    if not entry.get("setup_pending"):
        return None
    script = (_environment(project_id).get("setup") or "").strip()
    entry["setup_pending"] = False
    with _lock:
        state = _load()
        if str(project_id) in state:
            state[str(project_id)]["setup_pending"] = False
            _save(state)
    if not script:
        return None
    try:
        box.commands.run(f"mkdir -p {PROJECT_DIR}", timeout=30)
        result = box.commands.run(f"bash -lc {shlex.quote(script)}", cwd=PROJECT_DIR, timeout=600)
        if getattr(result, "exit_code", 0):
            return (getattr(result, "stderr", "") or getattr(result, "stdout", ""))[-2000:]
    except Exception as exc:  # noqa: BLE001 - a non-zero exit raises in the SDK
        detail = (getattr(exc, "stderr", "") or getattr(exc, "stdout", "") or type(exc).__name__)
        return f"The environment's setup script failed:\n{str(detail)[-2000:]}"
    return None


def _local_files(project_id: uuid.UUID | str) -> dict[str, Path]:
    root = project_root(uuid.UUID(str(project_id)))
    out: dict[str, Path] = {}
    if not root.exists():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".cache")]
        for name in filenames:
            path = Path(dirpath) / name
            try:
                if path.is_symlink() or path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            out[path.relative_to(root).as_posix()] = path
            if len(out) >= MAX_FILES:
                return out
    return out


def _digest(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def sync(project_id: uuid.UUID | str, box, entry: dict) -> int:
    """Copy new and changed project files into the sandbox; remove deleted ones. Returns files sent."""
    files = _local_files(project_id)
    synced: dict[str, str] = dict(entry.get("synced") or {})
    sent = 0
    for rel, path in files.items():
        digest = _digest(path)
        if synced.get(rel) == digest:
            continue
        box.files.write(f"{PROJECT_DIR}/{rel}", path.read_bytes())
        synced[rel] = digest
        sent += 1
    for rel in [r for r in synced if r not in files]:
        try:
            box.files.remove(f"{PROJECT_DIR}/{rel}")
        except Exception:  # noqa: BLE001 - already gone is fine
            pass
        synced.pop(rel, None)
    if not files:
        box.commands.run(f"mkdir -p {PROJECT_DIR}", timeout=30)
    entry["synced"] = synced
    with _lock:
        state = _load()
        if str(project_id) in state:
            state[str(project_id)]["synced"] = synced
            _save(state)
    return sent


def run(project_id: uuid.UUID | str, command: str, *, timeout: int | None = None) -> dict[str, Any]:
    """Run one shell command in the project's cloud computer.

    Output is collected as it streams, so a command stopped for taking too long still returns
    what it printed. Long output keeps its end and says how much was cut.
    """
    from app.services.command_output import clip, timeout_note

    settings = get_settings()
    box, entry = _open(project_id)
    sync(project_id, box, entry)
    setup_error = setup_once(project_id, box, entry)
    e2b = _sdk()
    if setup_error:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": setup_error, "sandbox_id": box.sandbox_id}
    limit = timeout or settings.cloud_command_timeout
    seen_out: list[str] = []
    seen_err: list[str] = []
    timed_out = False
    try:
        result = box.commands.run(command, cwd=PROJECT_DIR, timeout=limit,
                                  on_stdout=seen_out.append, on_stderr=seen_err.append)
        stdout, stderr, code = result.stdout, result.stderr, result.exit_code
    except e2b.CommandExitException as exc:
        stdout, stderr, code = exc.stdout, exc.stderr, exc.exit_code
    except e2b.TimeoutException:
        stdout, stderr, code, timed_out = "".join(map(str, seen_out)), "".join(map(str, seen_err)), -1, True
    stdout, cut_out = clip(stdout, OUTPUT_LIMIT)
    stderr, cut_err = clip(stderr, OUTPUT_LIMIT)
    if timed_out:
        note = timeout_note(limit)
        stderr = f"{stderr}\n{note}" if stderr else note
    return {"ok": code == 0, "exit_code": code, "stdout": stdout, "stderr": stderr, "timed_out": timed_out,
            "truncated": cut_out or cut_err, "sandbox_id": box.sandbox_id}


def start_background(project_id: uuid.UUID | str, command: str) -> dict[str, Any]:
    """Start a long-running command (dev server, watcher) that keeps going after this call returns.

    Its output goes to ``.saker/jobs/<job>.log`` in the project folder; read it with ``tail``.
    """
    box, entry = _open(project_id)
    sync(project_id, box, entry)
    setup_error = setup_once(project_id, box, entry)
    if setup_error:
        raise CloudBoxError(setup_error)
    job_id = uuid.uuid4().hex[:8]
    log = f"{JOBS_DIR}/{job_id}.log"
    pid_file = f"{JOBS_DIR}/{job_id}.pid"
    script = (f"mkdir -p {JOBS_DIR} && echo $$ > {pid_file} && "
              f"exec sh -c {shlex.quote(command)} > {log} 2>&1 < /dev/null")
    try:
        handle = box.commands.run(f"sh -c {shlex.quote(script)}", cwd=PROJECT_DIR, background=True, timeout=0)
    except Exception as exc:  # noqa: BLE001 - show a plain message, keep the detail in the log
        logger.exception("background start failed for %s", project_id)
        raise CloudBoxError("The command couldn't be started in the background.") from exc
    return {"job_id": job_id, "log": log, "pid_file": pid_file, "pid": getattr(handle, "pid", None),
            "sandbox_id": box.sandbox_id,
            "message": (f"Started in the background as job {job_id}. Its output goes to {log}. "
                        f"Read it with: tail -n 50 {log}. Stop it with: kill $(cat {pid_file})")}


def access_headers(box) -> dict[str, str]:
    """Headers that open a locked sandbox URL (sandboxes started before previews were made public)."""
    token = getattr(box, "traffic_access_token", None)
    return {"e2b-traffic-access-token": token} if isinstance(token, str) and token else {}


def preview_url(project_id: uuid.UUID | str, port: int) -> str:
    """A public link to an app listening on ``port`` inside the project's cloud computer."""
    if not 1 <= int(port) <= 65535:
        raise CloudBoxError("Pick a port between 1 and 65535.")
    box, _ = _open(project_id, create=False)
    return f"https://{box.get_host(int(port))}"


def status(project_id: uuid.UUID | str) -> dict[str, Any]:
    entry = _load().get(str(project_id))
    return {"enabled": enabled(), "running": bool(entry), "sandbox_id": (entry or {}).get("sandbox_id"),
            "idle_seconds": get_settings().e2b_idle_seconds}


def stop(project_id: uuid.UUID | str) -> bool:
    with _lock:
        state = _load()
        entry = state.pop(str(project_id), None)
        _save(state)
    if not entry:
        return False
    try:
        _sdk().Sandbox.kill(entry["sandbox_id"], api_key=get_settings().e2b_api_key)
    except Exception:  # noqa: BLE001 - already stopped is fine
        pass
    return True


def prompt_script(name: str) -> str:
    """The shell prompt: 'saker:~/<project>/src$' instead of 'user@e2b:~/project$'."""
    safe = re.sub(r"[^\w .-]", "", name or "")[:40].strip() or "project"
    return (f"SAKER_PROJECT='{safe}'\n"
            "PS1='\\[\\e[1;32m\\]saker\\[\\e[0m\\]:\\[\\e[1;34m\\]${PWD/#\\/home\\/user\\/project/\\~\\/$SAKER_PROJECT}"
            "\\[\\e[0m\\]\\$ '\n")


def _set_prompt(project_id, box) -> None:
    try:
        from app.models import Project

        with SessionLocal() as db:
            row = db.get(Project, uuid.UUID(str(project_id)))
            name = row.name if row else ""
        box.files.write("/home/user/.saker_prompt", prompt_script(name))
        box.commands.run("grep -q saker_prompt ~/.bashrc 2>/dev/null || "
                         "echo '[ -f ~/.saker_prompt ] && . ~/.saker_prompt' >> ~/.bashrc", timeout=20)
    except Exception:  # noqa: BLE001 - the default prompt still works
        pass


class Terminal:
    """An interactive shell on the project's cloud computer."""

    def __init__(self, project_id: uuid.UUID | str, *, cols: int, rows: int, on_data: Callable[[bytes], None]):
        e2b = _sdk()
        self.box, entry = _open(project_id)
        sync(project_id, self.box, entry)
        setup_once(project_id, self.box, entry)
        _set_prompt(project_id, self.box)
        self.handle = self.box.pty.create(e2b.PtySize(rows=rows, cols=cols), cwd=PROJECT_DIR, timeout=0)
        self.pid = self.handle.pid
        self.alive = True

        def pump() -> None:
            try:
                self.handle.wait(on_pty=on_data)
            except Exception:  # noqa: BLE001 - the shell exited or the box stopped
                pass
            finally:
                self.alive = False

        threading.Thread(target=pump, daemon=True, name=f"cloud-pty-{self.pid}").start()

    def write(self, data: bytes) -> None:
        self.box.pty.send_stdin(self.pid, data)

    def resize(self, cols: int, rows: int) -> None:
        self.box.pty.resize(self.pid, _sdk().PtySize(rows=rows, cols=cols))

    def close(self) -> None:
        self.alive = False
        try:
            self.box.pty.kill(self.pid)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ looking at a web page (the app it builds)

LOOK_SCRIPT = r'''
import json, sys
from playwright.sync_api import sync_playwright
url, mobile, full = sys.argv[1], sys.argv[2] == "1", sys.argv[3] == "1"
wait_for = sys.argv[4] if len(sys.argv) > 4 else ""
out = {"console": [], "failed": []}
with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-dev-shm-usage"])
    ctx = b.new_context(viewport={"width": 390, "height": 844} if mobile else {"width": 1280, "height": 800},
                        device_scale_factor=2 if mobile else 1, is_mobile=mobile, has_touch=mobile)
    page = ctx.new_page()
    page.on("console", lambda m: m.type in ("error", "warning") and out["console"].append(f"{m.type}: {m.text}"[:300]))
    page.on("pageerror", lambda e: out["console"].append(f"uncaught: {e}"[:300]))
    page.on("requestfailed", lambda r: out["failed"].append(f"{r.method} {r.url[:160]} ({r.failure})"[:240]))
    page.on("response", lambda r: r.status >= 400 and out["failed"].append(f"{r.status} {r.url[:160]}"))
    try:
        resp = page.goto(url, wait_until="load", timeout=30000)
        out["status"] = resp.status if resp else None
        try:
            page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass
        if wait_for:
            try:
                page.get_by_text(wait_for).first.wait_for(state="visible", timeout=15000)
                out["waited_for"] = {"text": wait_for, "found": True}
            except Exception:
                out["waited_for"] = {"text": wait_for, "found": False, "seconds": 15}
        page.wait_for_timeout(500)
        out["title"] = page.title()
        out["text"] = page.locator("body").inner_text(timeout=5000)[:4000]
        page.screenshot(path="/tmp/saker_look.jpg", type="jpeg", quality=70, full_page=full)
    except Exception as e:
        out["error"] = str(e).splitlines()[0][:300]
    b.close()
out["console"], out["failed"] = out["console"][:30], out["failed"][:30]
print("SAKER_LOOK" + json.dumps(out))
'''
LOOK_SETUP = ("python3 -c 'import playwright' 2>/dev/null && [ -d ~/.cache/ms-playwright ] || "
              "(pip install -q playwright >/dev/null 2>&1 || pip install -q --user playwright >/dev/null 2>&1; "
              "python3 -m playwright install --with-deps chromium >/dev/null 2>&1 || "
              "sudo -n python3 -m playwright install-deps chromium >/dev/null 2>&1; python3 -m playwright install chromium >/dev/null 2>&1)")


def _waited(report: dict[str, Any]) -> dict[str, Any]:
    """What happened with ``wait_for``, worded for the agent, so a missing text isn't read as a pass."""
    waited = report.get("waited_for")
    if not waited:
        return {}
    if waited.get("found"):
        return {"waited_for": waited}
    return {"waited_for": waited,
            "note": f"Waited {waited.get('seconds', 15)} seconds for \"{waited.get('text')}\", but it never showed. "
                    "The screenshot and text are the page as it was then."}


def look_at_page(project_id: uuid.UUID | str, *, url: str | None = None, port: int | None = None, path: str = "/",
                 mobile: bool = False, full_page: bool = False, wait_for: str | None = None) -> dict[str, Any]:
    """Open a page in a real browser on the project's cloud computer: the app it's running (by port) or a public page.
    Returns what's on it, console errors, failed requests and a screenshot (base64 JPEG).
    ``wait_for`` is text to wait for (up to 15 seconds) before looking, for pages that load their data late."""
    wait_for = (wait_for or "").strip()[:200] or None
    import base64
    import json as _json

    if port is not None:
        if not 1 <= int(port) <= 65535:
            raise CloudBoxError("Pick a port between 1 and 65535.")
        target = f"http://localhost:{int(port)}/{str(path or '/').lstrip('/')}"
    else:
        target = str(url or "").strip()
        if not target.startswith(("http://", "https://")):
            raise CloudBoxError("Give a full http(s) address, or the port your app runs on.")
        from app.services import webfetch

        try:
            webfetch._check_public(target)  # public addresses only (the app in the box is reached by port)
        except webfetch.FetchError as exc:
            raise CloudBoxError(str(exc)) from exc
    from app.services import page_look

    if page_look.available():
        # Fast path: a browser on the Saker Code server. The app in the cloud computer is reached at its preview address.
        shown = target
        headers: dict[str, str] = {}
        if port is not None:
            box, _ = _open(project_id, create=False)
            target = f"https://{box.get_host(int(port))}/{str(path or '/').lstrip('/')}"
            headers = access_headers(box)
        try:
            report = page_look.look(target, mobile=mobile, full_page=full_page, headers=headers or None, wait_for=wait_for)
        except page_look.LookError as exc:
            raise CloudBoxError(str(exc)) from exc
        if report.get("error"):
            hint = (" Is the app running? Start it in the background first (run_terminal with background=true), e.g. npm run dev -- --host 0.0.0.0"
                    if port else "")
            return {"ok": False, "url": shown, "error": report["error"] + hint, "console": report.get("console", [])}
        if (report.get("status") or 0) >= 400:
            # An error page is not the app: don't let the agent call this verified.
            return {"ok": False, "url": shown, "status": report.get("status"),
                    "error": f"The page answered {report.get('status')} instead of loading the app. Text on it: "
                             + (report.get("text") or "")[:300],
                    "console": report.get("console", []), "_image": report.get("image")}
        return {"ok": True, "url": shown if port is not None else report.get("final_url") or target, "status": report.get("status"),
                "title": report.get("title", ""), "text": report.get("text", ""), "console": report.get("console", []),
                "failed_requests": report.get("failed", []), "viewport": "phone" if mobile else "desktop",
                **_waited(report), "_image": report.get("image")}

    box, entry = _open(project_id)
    e2b = _sdk()
    if not entry.get("browser_ready"):
        try:
            box.commands.run(f"bash -lc {shlex.quote(LOOK_SETUP)}", timeout=420)
        except Exception as exc:  # noqa: BLE001
            logger.info("browser setup on cloud box failed: %s", type(exc).__name__)
        with _lock:
            state = _load()
            if str(project_id) in state:
                state[str(project_id)]["browser_ready"] = True
                _save(state)
    box.files.write("/tmp/saker_look.py", LOOK_SCRIPT)
    command = f"python3 /tmp/saker_look.py {shlex.quote(target)} {'1' if mobile else '0'} {'1' if full_page else '0'}"
    if wait_for:
        command += f" {shlex.quote(wait_for)}"
    try:
        result = box.commands.run(command, timeout=90)
        stdout = result.stdout
    except e2b.CommandExitException as exc:
        stdout = exc.stdout or ""
        if "SAKER_LOOK" not in stdout:
            raise CloudBoxError("The browser couldn't open on the cloud computer: " + (exc.stderr or "")[-300:]) from exc
    except e2b.TimeoutException as exc:
        raise CloudBoxError("The page took too long to open.") from exc
    marker = stdout.rfind("SAKER_LOOK")
    if marker < 0:
        raise CloudBoxError("The browser didn't report back.")
    report = _json.loads(stdout[marker + len("SAKER_LOOK"):].strip().splitlines()[0])
    if report.get("error"):
        hint = " Is the app running? Start it in the background first (run_terminal with background=true), e.g. npm run dev -- --host 0.0.0.0" if port else ""
        return {"ok": False, "url": target, "error": report["error"] + hint, "console": report.get("console", [])}
    image = None
    try:
        data = box.files.read("/tmp/saker_look.jpg", format="bytes")
        image = {"media_type": "image/jpeg", "data": base64.b64encode(bytes(data)).decode()}
    except Exception:  # noqa: BLE001 - the text report still helps
        pass
    return {"ok": True, "url": target, "status": report.get("status"), "title": report.get("title", ""),
            "text": report.get("text", ""), "console": report.get("console", []), "failed_requests": report.get("failed", []),
            "viewport": "phone" if mobile else "desktop", **_waited(report), "_image": image}
