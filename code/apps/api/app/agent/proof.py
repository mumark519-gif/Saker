"""Proof of done for Saker Code agent tasks.

Ported from Saker Work's coding proof. When the agent says it is finished
and it changed files, Saker Code does not take its word for it:

1. It picks the project's verification command (explicit ``verify_command``
   in the task context, else detected from the project: npm test, pytest,
   go test, cargo test).
2. It fingerprints the workspace, runs the command once in the sandbox as an
   *independent final run* (not a command the model chose to report), and
   fingerprints the workspace again.
3. The task is "proven" only if the command exits 0 AND the verification run
   did not modify source files AND the agent did not weaken the tests (delete a
   test file, remove tests, or add skips) AND, when it changed code, it added or
   updated a test that covers the change. Passing old tests alone doesn't prove
   new behavior, so that case is recorded as "untested", never as passed.

If verification fails, the engine hands the failure back to the agent for a
bounded number of repair cycles. If the project has no test command or the
sandbox is unavailable, the result is recorded honestly as ``unavailable``,
never as passed.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services.files import project_root
from app.services.sandbox import run_command

MAX_REPAIR_CYCLES = 2
MAX_FINGERPRINT_FILES = 5_000
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", ".venv", "venv", "dist", "build", ".next", "target"}
OUTPUT_TAIL = 4_000


CODE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".cs", ".swift", ".c", ".cc", ".cpp", ".h"}
_TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs)/|(^|/)test_[^/]+\.py$|_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$|(^|/)src/test/|Tests?\.(java|kt|cs)$"
)
_TEST_DEFS = re.compile(r"^\s*(async\s+)?def\s+test_|\b(it|test)\s*\(|^\s*func\s+Test\w*\(|#\[test\]|@Test\b", re.M)
_SKIPS = re.compile(
    r"pytest\.mark\.(skip|xfail)|pytest\.skip\(|unittest\.skip|\b(it|test|describe)\.(skip|todo)\(|\bx(it|describe|test)\(|"
    r"\b(it|test|describe)\.only\(|t\.Skip(Now|f)?\(|#\[ignore\]|@(Disabled|Ignore)\b"
)
_ASSERTS = re.compile(r"\bassert\b|\bexpect\s*\(|\bt\.(Error|Errorf|Fatal|Fatalf)\(|assert_eq!|assert!|\bassert[A-Z]\w*\(")


def is_test_path(path: str) -> bool:
    return bool(_TEST_PATH.search(path.replace("\\", "/")))


def _net_changes(file_changes: list[dict[str, Any]]) -> dict[str, tuple[str, str]]:
    """path -> (content before the task's first change, content after its last change)."""
    out: dict[str, tuple[str, str]] = {}
    for change in file_changes:
        path = str(change.get("path") or "")
        if not change.get("ok") or not path:
            continue
        before = change.get("before") if isinstance(change.get("before"), str) else ""
        after = change.get("after") if isinstance(change.get("after"), str) else ""
        out[path] = (out[path][0] if path in out else before, after)
    return out


def test_integrity(file_changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Did the agent weaken the tests, and did it test what it changed?"""
    problems: list[str] = []
    warnings: list[str] = []
    touched_tests: list[str] = []
    code_changed: list[str] = []
    for path, (before, after) in _net_changes(file_changes).items():
        if is_test_path(path):
            if before and not after:
                problems.append(f"Deleted the test file {path}.")
                continue
            if before == after:
                continue
            removed = len(_TEST_DEFS.findall(before)) - len(_TEST_DEFS.findall(after))
            if removed > 0:
                problems.append(f"Removed {removed} test{'s' if removed != 1 else ''} from {path}.")
            if len(_SKIPS.findall(after)) > len(_SKIPS.findall(before)):
                problems.append(f"Skipped or narrowed tests in {path}.")
            if len(_ASSERTS.findall(after)) < len(_ASSERTS.findall(before)):
                warnings.append(f"Fewer checks in {path} than before.")
            if after and len(_TEST_DEFS.findall(after)) > 0:
                touched_tests.append(path)
        elif Path(path).suffix.lower() in CODE_EXTENSIONS and before != after:
            code_changed.append(path)
    return {
        "tests_weakened": problems,
        "warnings": warnings,
        "tests_added_or_updated": sorted(touched_tests),
        "code_changed": sorted(code_changed),
        "covers_change": bool(touched_tests) or not code_changed,
    }


def detect_verification_command(project_id: uuid.UUID, context: dict[str, Any] | None = None) -> str | None:
    """Return the command that proves this project works, or None if unknown."""
    explicit = str((context or {}).get("verify_command") or "").strip()
    if explicit:
        return explicit
    root = project_root(project_id)
    package = root / "package.json"
    if package.is_file():
        try:
            scripts = (json.loads(package.read_text(encoding="utf-8")) or {}).get("scripts") or {}
        except (OSError, ValueError):
            scripts = {}
        test = str(scripts.get("test") or "")
        if test and "no test specified" not in test:
            return "npm test"
    if (root / "pytest.ini").is_file() or (root / "conftest.py").is_file() or _pyproject_has_pytest(root) or _has_python_tests(root):
        return "python -m pytest -q"
    if (root / "go.mod").is_file():
        return "go test ./..."
    if (root / "Cargo.toml").is_file():
        return "cargo test"
    return None


def _pyproject_has_pytest(root: Path) -> bool:
    path = root / "pyproject.toml"
    try:
        return path.is_file() and "pytest" in path.read_text(encoding="utf-8")
    except OSError:
        return False


def _has_python_tests(root: Path) -> bool:
    tests = root / "tests"
    return tests.is_dir() and any(tests.glob("test_*.py"))


def workspace_fingerprint(project_id: uuid.UUID) -> str:
    """Hash every source file path and content, so changes during verification are visible."""
    root = project_root(project_id)
    digest = hashlib.sha256()
    count = 0
    for path in sorted(root.rglob("*")):
        if count >= MAX_FINGERPRINT_FILES:
            digest.update(b"<truncated>")
            break
        if not path.is_file() or any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        try:
            digest.update(str(path.relative_to(root)).encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest())
        except OSError:
            continue
        count += 1
    return digest.hexdigest()


def verify_completion(project_id: uuid.UUID, context: dict[str, Any] | None,
                      file_changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Run the independent final verification and return a Proof record."""
    now = datetime.now(timezone.utc).isoformat()
    changed = sorted({str(c.get("path")) for c in file_changes if c.get("ok") and c.get("path")})
    if not changed:
        return {"status": "skipped", "reason": "The task changed no files, so there was nothing to verify.",
                "changed_files": [], "checked_at": now}
    command = detect_verification_command(project_id, context)
    if not command:
        return {"status": "unavailable", "changed_files": changed, "checked_at": now,
                "reason": "No test command was found. Add a test script or set verify_command to prove changes."}
    before = workspace_fingerprint(project_id)
    started = time.monotonic()
    # Test commands are on the sandbox allowlist; anything else needs the
    # owner's explicit verify_command, which counts as their approval.
    explicit = bool(str((context or {}).get("verify_command") or "").strip())
    result = run_command(project_id, command, approved=explicit)
    duration = round(time.monotonic() - started, 2)
    after = workspace_fingerprint(project_id)
    record: dict[str, Any] = {
        "command": command,
        "command_sha256": hashlib.sha256(command.encode()).hexdigest(),
        "exit_code": result.exit_code,
        "duration_seconds": duration,
        "stdout_tail": (result.stdout or "")[-OUTPUT_TAIL:],
        "stderr_tail": (result.stderr or "")[-OUTPUT_TAIL:],
        "workspace_before": before,
        "workspace_after": after,
        "source_unchanged_during_check": before == after,
        "independent_final_run": True,
        "changed_files": changed,
        "checked_at": now,
    }
    integrity = test_integrity(file_changes)
    record["tests"] = integrity
    if integrity["tests_weakened"]:
        # Weakened tests make any pass meaningless, whatever the command returned.
        return {**record, "status": "failed",
                "reason": "The change weakened the tests: " + " ".join(integrity["tests_weakened"])}
    if result.blocked:
        return {**record, "status": "unavailable", "reason": result.reason or "The sandbox could not run the check."}
    if result.exit_code == 0 and before == after and not integrity["covers_change"]:
        return {**record, "status": "untested",
                "reason": "The tests pass, but no test was added or updated for the changed code, so the new behavior isn't proven."}
    if result.exit_code == 0 and before == after:
        return {**record, "status": "passed"}
    reason = ("The verification run modified source files, so its result cannot prove the change."
              if result.exit_code == 0 else f"`{command}` exited with code {result.exit_code}.")
    return {**record, "status": "failed", "reason": reason}


def repair_prompt(proof: dict[str, Any], cycle: int) -> str:
    return (
        f"Saker Code ran an independent final check and it did not prove the work "
        f"(status: {proof.get('status')}, repair cycle {cycle} of {MAX_REPAIR_CYCLES}).\n"
        f"Reason: {proof.get('reason')}\n"
        f"Command: {proof.get('command')}\n"
        f"stdout (tail):\n{proof.get('stdout_tail', '')[-3000:]}\n"
        f"stderr (tail):\n{proof.get('stderr_tail', '')[-3000:]}\n"
        "Fix the underlying problem. Do not weaken, skip or delete tests to make the check pass; "
        "restore any test you removed. If the reason says no test covers the change, add or update a "
        "focused test that fails without your change and passes with it. "
        "When the code is fixed, finish with a summary."
    )
