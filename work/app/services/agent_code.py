"""Run Python for Saker's agent on a cloud computer (E2B), one per task.

The agent writes code to analyze data, make charts or build files (spreadsheets,
documents, PDFs). It runs in an isolated E2B sandbox, never on this server.
Files the code saves in ``/home/user/output`` come back as downloads on the task.
The sandbox is shut down when the task ends, and it stops by itself when idle.
"""
from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from app.core.settings import settings

log = logging.getLogger(__name__)

WORK_DIR = "/home/user"
OUTPUT_DIR = f"{WORK_DIR}/output"
IDLE_SECONDS = 600
RUN_TIMEOUT = 180
SETUP = ("pip install --quiet --disable-pip-version-check pandas numpy matplotlib openpyxl python-docx "
         "reportlab python-pptx 2>&1 | tail -2")
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_MEDIA_BYTES = 300 * 1024 * 1024  # edited videos come back as downloads too
MEDIA_RUN_TIMEOUT = 900  # encoding a video takes longer than a data script
INPUT_DIR = f"{WORK_DIR}/input"
MEDIA_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".gif", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
# ffmpeg (with ffprobe, libass for captions and fonts for titles). Falls back to a static build from pip.
FFMPEG_SETUP = ("command -v ffmpeg >/dev/null 2>&1 || (sudo -n apt-get update -qq >/dev/null 2>&1 && "
                "sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg fonts-dejavu-core fonts-noto-color-emoji >/dev/null 2>&1) "
                "|| (pip install --quiet imageio-ffmpeg && mkdir -p ~/.local/bin && "
                "ln -sf \"$(python3 -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())')\" ~/.local/bin/ffmpeg)")
MAX_FILES_PER_RUN = 10
OUTPUT_LIMIT = 12_000


class CodeRunError(RuntimeError):
    """A problem running code; the message is safe to show and to give the model."""


def _key() -> str:
    return (settings.e2b_api_key or "").strip()


def enabled() -> bool:
    return bool(_key())


def _sdk():
    import e2b

    return e2b


def _box(agent: dict):
    """Reconnect to this task's sandbox, or start one and install the data libraries."""
    e2b = _sdk()
    sandbox_id = agent.get("sandbox_id")
    if sandbox_id:
        try:
            box = e2b.Sandbox.connect(sandbox_id, api_key=_key())
            box.set_timeout(IDLE_SECONDS)
            return box
        except Exception:  # noqa: BLE001 - expired: start a new one
            agent.pop("sandbox_id", None)
    try:
        box = e2b.Sandbox.create(timeout=IDLE_SECONDS, api_key=_key(), metadata={"saker": "work"})
    except Exception as exc:  # noqa: BLE001
        raise CodeRunError("Couldn't start a cloud computer to run code. Try again in a moment.") from exc
    agent["sandbox_id"] = box.sandbox_id
    box.commands.run(f"mkdir -p {OUTPUT_DIR} && {SETUP}", timeout=240)
    return box


def _put_inputs(box, agent: dict, inputs: list[tuple[str, str]]) -> bool:
    """Copy the person's attached files to the computer once. Returns True if any are media (videos, audio)."""
    done = set(agent.get("inputs_ready") or [])
    has_media = bool(agent.get("ffmpeg_ready"))
    for name, path in inputs:
        if Path(name).suffix.lower() in MEDIA_SUFFIXES:
            has_media = True
        if name in done:
            continue
        with open(path, "rb") as fh:
            box.files.write(f"{INPUT_DIR}/{name}", fh)
        done.add(name)
    agent["inputs_ready"] = sorted(done)
    if has_media and not agent.get("ffmpeg_ready"):
        box.commands.run(FFMPEG_SETUP, timeout=300)
        agent["ffmpeg_ready"] = True
    return has_media


def run_python(agent: dict, username: str, code: str, inputs: list[tuple[str, str]] | None = None) -> tuple[str, list[dict[str, Any]]]:
    """Run ``code``; return what it printed and the files it saved (stored for download).

    ``inputs`` are (file name, local path) pairs: the person's attachments, placed in /home/user/input.
    """
    e2b = _sdk()
    box = _box(agent)
    box.commands.run(f"mkdir -p {INPUT_DIR}", timeout=30)
    media = _put_inputs(box, agent, inputs or []) or any(w in code for w in ("ffmpeg", "ffprobe", "moviepy"))
    if media and not agent.get("ffmpeg_ready"):
        box.commands.run(FFMPEG_SETUP, timeout=300)
        agent["ffmpeg_ready"] = True
    limit = MEDIA_RUN_TIMEOUT if media else RUN_TIMEOUT
    if media:
        box.set_timeout(max(IDLE_SECONDS, MEDIA_RUN_TIMEOUT + 120))
    before = {entry.path for entry in box.files.list(OUTPUT_DIR)}
    script = f"{WORK_DIR}/step_{uuid.uuid4().hex[:8]}.py"
    box.files.write(script, code)
    try:
        result = box.commands.run(f"cd {WORK_DIR} && PATH=$HOME/.local/bin:$PATH python3 {script}", timeout=limit)
        stdout, stderr, code_ = result.stdout, result.stderr, result.exit_code
    except e2b.CommandExitException as exc:
        stdout, stderr, code_ = exc.stdout, exc.stderr, exc.exit_code
    except e2b.TimeoutException as exc:
        raise CodeRunError(f"The code ran longer than {limit} seconds and was stopped. Try a shorter step, or a faster preset.") from exc
    files = _collect(box, username, script, before)
    out = (stdout or "")[-OUTPUT_LIMIT:]
    if stderr:
        out += f"\n[stderr]\n{(stderr or '')[-OUTPUT_LIMIT:]}"
    if code_:
        out += f"\n[exit code {code_}]"
    out = out.strip() or "(the code printed nothing)"
    if not files:
        out += (f"\n[no new files in {OUTPUT_DIR}. To give the person a file, save it there, "
                f"for example {OUTPUT_DIR}/report.xlsx]")
    return out, files


def _collect(box, username: str, marker: str, before: set[str]) -> list[dict[str, Any]]:
    """New files in the output folder since ``marker`` was written, stored as downloads for the person."""
    from app.services.artifact_storage import artifact_metadata, user_artifact_root

    files: list[dict[str, Any]] = []
    script = marker
    # Ask the machine itself which files are new: robust to how listings are reported.
    try:
        # New files only, without Python's cache files or hidden files (they're not something to hand over).
        found = box.commands.run(f"find {OUTPUT_DIR} -maxdepth 2 -type f -newer {script} -not -path '*/__pycache__/*' "
                                 f"-not -name '*.pyc' -not -name '.*' 2>/dev/null | head -20", timeout=30)
        paths = [line.strip() for line in (found.stdout or "").splitlines() if line.strip()]
    except Exception:  # noqa: BLE001
        paths = []
    if not paths:
        paths = [entry.path for entry in box.files.list(OUTPUT_DIR)
                 if entry.path not in before and not str(getattr(entry, "type", "")).lower().endswith("dir")
                 and not Path(entry.path).name.startswith(".") and not entry.path.endswith(".pyc")]
    for path in paths[:MAX_FILES_PER_RUN]:
        data = box.files.read(path, format="bytes")
        cap = MAX_MEDIA_BYTES if Path(path).suffix.lower() in MEDIA_SUFFIXES else MAX_FILE_BYTES
        if len(data) > cap:
            log.info("Skipped an output file over %s MB", cap // (1024 * 1024))
            continue
        name = Path(path).name
        suffix = Path(name).suffix.lower()[:10]
        stored = user_artifact_root(username) / f"{uuid.uuid4().hex}{suffix}"
        stored.write_bytes(bytes(data))
        meta = artifact_metadata(stored)
        files.append({"id": meta["artifact_id"], "title": name, "kind": meta["type"], "url": meta["download"],
                      "size": len(data)})
    return files


SHELL_TIMEOUT = 600
SHELL_DIR = f"{WORK_DIR}/work"
BLOCKED = ("rm -rf /", ":(){", "mkfs", "shutdown", "reboot", "/dev/sd")


def run_command(agent: dict, username: str, command: str, inputs: list[tuple[str, str]] | None = None,
                timeout: int | None = None) -> tuple[str, list[dict[str, Any]]]:
    """Run a shell command on the task's cloud computer, like a real terminal: install tools (pip, npm, apt with
    sudo), clone public repos, build, run tests. The same computer as run_python, so files carry over between them.
    Returns what it printed and the files it saved to the output folder (stored for download)."""
    e2b = _sdk()
    command = (command or "").strip()
    if not command:
        raise CodeRunError("Give a command to run.")
    if any(bad in command for bad in BLOCKED):
        raise CodeRunError("That command could wreck the computer. Do it another way.")
    box = _box(agent)
    box.commands.run(f"mkdir -p {INPUT_DIR} {SHELL_DIR} {WORK_DIR}/.saker", timeout=30)
    _put_inputs(box, agent, inputs or [])
    limit = max(10, min(int(timeout or SHELL_TIMEOUT), SHELL_TIMEOUT))
    box.set_timeout(max(IDLE_SECONDS, limit + 120))
    marker = f"{WORK_DIR}/.saker/cmd_{uuid.uuid4().hex[:8]}"
    box.files.write(marker, "")
    before = {entry.path for entry in box.files.list(OUTPUT_DIR)}
    # A login shell in the work folder, with the user's own bins on PATH (pip --user, npm globals, ffmpeg).
    wrapped = f"cd {SHELL_DIR} && export PATH=$HOME/.local/bin:$HOME/.npm-global/bin:$PATH && {command}"
    try:
        result = box.commands.run(f"bash -lc {_quote(wrapped)}", timeout=limit)
        stdout, stderr, code_ = result.stdout, result.stderr, result.exit_code
    except e2b.CommandExitException as exc:
        stdout, stderr, code_ = exc.stdout, exc.stderr, exc.exit_code
    except e2b.TimeoutException as exc:
        raise CodeRunError(f"The command ran longer than {limit} seconds and was stopped. Run long jobs in the "
                           "background (nohup … &) and check on them, or split the work.") from exc
    files = _collect(box, username, marker, before)
    out = (stdout or "")[-OUTPUT_LIMIT:]
    if stderr:
        out += f"\n{(stderr or '')[-OUTPUT_LIMIT:]}"
    out = out.strip() or "(no output)"
    out += f"\n[exit code {code_ or 0}]"
    return out, files


def _quote(text: str) -> str:
    import shlex

    return shlex.quote(text)


LOOK_SCRIPT = """import sys
from PIL import Image, ImageSequence
path, out, page = sys.argv[1], sys.argv[2], int(sys.argv[3])
if path.lower().endswith(".pdf"):
    try:
        import pymupdf
    except ImportError:
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "pymupdf"], check=True)
        import pymupdf
    doc = pymupdf.open(path)
    pix = doc[min(max(page, 1), len(doc)) - 1].get_pixmap(dpi=110)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
else:
    im = next(ImageSequence.Iterator(Image.open(path)))
im.thumbnail((1280, 1280))
im.convert("RGB").save(out, quality=82)
"""


def look_at(agent: dict, path: str, page: int = 1, inputs: list[tuple[str, str]] | None = None) -> tuple[str, str]:
    """An image, video frame or PDF page on the computer, made small enough for the model to look at.
    ``inputs`` (the person's attachments) are copied first, so an attached photo or scan can be looked at
    before any code ran. Returns (media type, base64)."""
    import base64
    import shlex

    if not path.startswith(WORK_DIR + "/") or ".." in path:
        raise CodeRunError(f"Give a path under {WORK_DIR}, like {OUTPUT_DIR}/frame_01.jpg.")
    box = _box(agent)
    if inputs and path.startswith(INPUT_DIR + "/"):
        box.commands.run(f"mkdir -p {INPUT_DIR}", timeout=30)
        _put_inputs(box, agent, [item for item in inputs if item[0] == Path(path).name])
    # Fresh helper files in the person's own folder each time: a shared /tmp file can belong to another user.
    stem = f"{WORK_DIR}/.saker/look_{uuid.uuid4().hex[:8]}"
    helper, preview = f"{stem}.py", f"{stem}.jpg"
    box.files.write(helper, LOOK_SCRIPT)
    try:
        box.commands.run(f"python3 {helper} {shlex.quote(path)} {preview} {int(page)}", timeout=90)
    except Exception as exc:  # noqa: BLE001
        raise CodeRunError("Couldn't open that file. Check the path; images, video frames (JPEG/PNG) and PDFs can be looked at.") from exc
    data = box.files.read(preview, format="bytes")
    try:
        box.commands.run(f"rm -f {helper} {preview}", timeout=30)
    except Exception:  # noqa: BLE001 - leftovers are harmless
        pass
    return "image/jpeg", base64.b64encode(bytes(data)).decode()


def stop(agent: dict) -> None:
    sandbox_id = agent.pop("sandbox_id", None)
    if not sandbox_id or not enabled():
        return
    try:
        _sdk().Sandbox.kill(sandbox_id, api_key=_key())
    except Exception:  # noqa: BLE001 - already gone is fine
        pass
