"""Build a source-only release archive without local credentials or runtime data.

Uses an explicit source allowlist, rejects links/reparse points, scans common
credential formats, and records SHA-256 hashes. Does not modify the checkout.
This is a packaging guard, not a substitute for a professional secrets audit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import unicodedata
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

SOURCE_ROOTS = frozenset({"app", "frontend", "tests", "scripts", "migrations", "docs", "infra", "clients", "sdk", "sdks", "cli", ".github"})
# Top-level files must be reviewed individually: an extension alone does not
# distinguish project metadata from a private memo or a customer export.
ROOT_FILES = frozenset({
    "readme.md", "license", "license.md", "license.txt", "notice", "notice.md",
    "pyproject.toml", "requirements.txt", "requirements-dev.txt", "pytest.ini", "alembic.ini",
    "dockerfile", ".dockerignore", ".gitignore", ".env.example", "makefile",
    "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml",
    "uv.lock", "poetry.lock",
})
EXCLUDED_DIRS = frozenset({
    "node_modules", "__pycache__", ".git", ".venv", "venv", "env", "dist", "build", "target",
    ".pytest_cache", ".ruff_cache", ".mypy_cache", ".next", ".expo", "coverage", "htmlcov",
    "data", "uploads", "generated", "logs", "secrets", "credentials", ".aws", ".ssh",
    ".terraform", ".test-tmp", ".tmp", "tmp", "temp", "cache", "exports", "backups", "private",
    "test-results", "playwright-report", "checkpoints", "model_weights", "transformer_output",
})
# This is an importable Python package, not the checkout's runtime data tree.
SOURCE_DATA_DIRS: frozenset[tuple[str, ...]] = frozenset()
TEXT_SUFFIXES = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json", ".css", ".html", ".md", ".txt", ".toml", ".ini", ".yaml", ".yml", ".sql", ".sh", ".ps1", ".tf", ".hcl", ".xml", ".conf", ".mako"})
ASSET_SUFFIXES = frozenset({".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff", ".woff2"})
SPECIAL_FILES = frozenset({"dockerfile", ".dockerignore", ".gitignore", ".env.example", "license", "makefile", ".npmrc", ".nvmrc"})
CREDENTIAL_PATTERNS = (
    re.compile(rb"\b(?:sk-(?:proj-|ant-)?)[A-Za-z0-9_-]{24,}"),
    re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"),
    re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(rb"\bAIza[A-Za-z0-9_-]{30,}"),
    re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{20,}"),
    re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
    re.compile(rb"(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://[^\s/:]+:[^\s/@]+@", re.I),
    re.compile(rb"(?i)(?:_authToken|aws_secret_access_key)\s*[=:]\s*['\"]?[A-Za-z0-9/+_-]{24,}"),
)
ENV_ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")
SENSITIVE_ENV_NAME = re.compile(r"(?:^|_)(?:key|token|password|passwd|secret|credential|credentials)(?:_|$)", re.I)
# Explicit non-secret configuration, not a blanket exemption for token fields.
NUMERIC_ENV_SETTINGS = frozenset({"ACCESS_TOKEN_EXPIRE_MINUTES"})
PLACEHOLDER = re.compile(
    r"(?:your[-_][a-z0-9_-]+|replace[-_]me(?:[-_][a-z0-9_-]+)?|change[-_]me(?:[-_][a-z0-9_-]+)?"
    r"|example(?:[-_][a-z0-9_-]+)?|placeholder(?:[-_][a-z0-9_-]+)?|<[^<>\r\n]+>|\$\{[A-Z_][A-Z0-9_]*\})",
    re.I,
)


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _linked(path: Path) -> bool:
    return _is_link(path.lstat())


def _identity(info: os.stat_result) -> tuple:
    return info.st_dev, info.st_ino, info.st_mode


def _checked_parents(path: Path) -> tuple:
    """Reject linked ancestors, including a link supplied as the root itself."""
    parents = []
    for parent in reversed((path, *path.parents)):
        info = parent.lstat()
        if _is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("Release paths must use ordinary directories without links or reparse points.")
        parents.append((parent, _identity(info)))
    return tuple(parents)


def _source_root(root: Path) -> Path:
    root = Path(os.path.abspath(root))
    _checked_parents(root)
    return root


def _directory_allowed(relative: Path) -> bool:
    parts = tuple(part.casefold() for part in relative.parts)
    return (
        parts[0] in SOURCE_ROOTS
        and (parts[-1] not in EXCLUDED_DIRS or parts in SOURCE_DATA_DIRS)
        and not parts[-1].startswith((".pytest-", ".test-", ".tmp-", ".audit_tmp_", ".falcon-premium-backup-"))
    )


def _archive_name(path: Path, root: Path) -> str:
    relative = path.relative_to(root)
    for part in relative.parts:
        if any(ord(char) < 32 or char in "\\:" for char in part) or part.endswith((" ", ".")):
            raise ValueError("A source filename is not portable to a release archive.")
    return relative.as_posix()


def source_files(root: Path):
    root = _source_root(root)

    def fail_walk(error):
        raise OSError("Unable to enumerate all release source files.") from error

    for directory, names, files in os.walk(root, followlinks=False, onerror=fail_walk):
        directory_path = Path(directory)
        relative = directory_path.relative_to(root)
        names[:] = sorted(name for name in names
                          if _directory_allowed(relative / name)
                          and not _linked(directory_path / name))
        for name in sorted(files):
            path = directory_path / name
            suffix = path.suffix.lower()
            folded = name.casefold()
            if not relative.parts and folded not in ROOT_FILES:
                continue
            if folded.startswith(".env") and folded != ".env.example":
                continue
            if any(word in folded for word in ("credentials", "secrets", ".backup", ".bak")):
                continue
            if relative.parts and folded not in SPECIAL_FILES and suffix not in TEXT_SUFFIXES | ASSET_SUFFIXES:
                continue
            if suffix in ASSET_SUFFIXES and (not relative.parts or relative.parts[0].casefold() not in {"frontend", "clients"}):
                continue
            # Within the code-only data exception do not include adjacent exports.
            if tuple(part.casefold() for part in relative.parts) in SOURCE_DATA_DIRS and suffix != ".py":
                continue
            if not _linked(path):
                yield path


def _read_source(path: Path, root: Path) -> bytes:
    relative = _archive_name(path, root)
    parents = _checked_parents(path.parent)
    before = path.lstat()
    if _is_link(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError(f"Unsafe source file in {relative}; source release refused.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as source:
        opened = os.fstat(source.fileno())
        if _identity(opened) != _identity(before) or opened.st_nlink != 1:
            raise ValueError(f"Source changed in {relative}; source release refused.")
        # Check the ancestors again before reading the opened handle.
        if _checked_parents(path.parent) != parents:
            raise ValueError(f"Source changed in {relative}; source release refused.")
        content = source.read()
        after = os.fstat(source.fileno())
    current = path.lstat()
    if (
        _identity(current) != _identity(before)
        or after.st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns
        or current.st_size != after.st_size or current.st_mtime_ns != after.st_mtime_ns
        or current.st_nlink != 1 or len(content) != after.st_size
        or _checked_parents(path.parent) != parents
    ):
        raise ValueError(f"Source changed in {relative}; source release refused.")
    return content


def _has_env_credential(content: bytes) -> bool:
    """Examples may contain empty values or explicit placeholders, never secrets."""
    for line in content.decode("utf-8-sig").splitlines():
        match = ENV_ASSIGNMENT.fullmatch(line)
        if not match or not SENSITIVE_ENV_NAME.search(match[1]):
            continue
        value = re.split(r"\s+#", match[2], maxsplit=1)[0].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if match[1] in NUMERIC_ENV_SETTINGS and re.fullmatch(r"[0-9]{1,6}", value):
            continue
        if value and not PLACEHOLDER.fullmatch(value):
            return True
    return False


def build_archive(root: Path, destination: Path) -> dict:
    root = _source_root(root)
    destination = Path(os.path.abspath(destination))
    if destination.suffix.lower() != ".zip":
        raise ValueError("The source archive must use a .zip extension.")
    if os.path.lexists(destination):
        raise FileExistsError("Refusing to overwrite an existing release archive.")
    files = []
    manifest = {}
    portable_names = set()
    for path in source_files(root):
        relative = _archive_name(path, root)
        portable_name = unicodedata.normalize("NFC", relative).casefold()
        if portable_name in portable_names:
            raise ValueError("Source filenames collide on a case-insensitive filesystem.")
        portable_names.add(portable_name)
        content = _read_source(path, root)
        if any(pattern.search(content) for pattern in CREDENTIAL_PATTERNS) or (
            path.name.casefold() == ".env.example" and _has_env_credential(content)
        ):
            # Never include the matched credential in an exception or log.
            raise ValueError(f"Possible credential in {relative}; source release refused.")
        files.append((relative, content))
        manifest[relative] = {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
    if not files:
        raise ValueError("No source files selected.")
    report = {"schema_version": 1, "kind": "source-only", "files": manifest,
              "notice": "Excludes environment secrets, installed dependencies, runtime data and model weights. Run a full secret scan before distribution."}
    # Inspect existing ancestors before mkdir so an output link is never followed.
    existing_parent = destination.parent
    while not existing_parent.exists() and not existing_parent.is_symlink():
        existing_parent = existing_parent.parent
    _checked_parents(existing_parent)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _checked_parents(destination.parent)
    with ZipFile(destination, "x", compression=ZIP_DEFLATED) as archive:
        for relative, content in files + [("release-manifest.json", json.dumps(report, indent=2, sort_keys=True).encode())]:
            entry = ZipInfo(relative, date_time=(2026, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    arguments = parser.parse_args()
    report = build_archive(arguments.root, arguments.destination)
    print(f"Created source archive with {len(report['files'])} files and a SHA-256 manifest.")


if __name__ == "__main__":
    main()
