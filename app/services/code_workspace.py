"""Owned source workspaces with atomic, explicitly reviewed changes.

Paths are logical repository paths, never paths passed to the operating system.
Source is stored in the application database so file revisions and proposal decisions
commit together. Terminal/Git execution must use a separate sandbox materializer;
this module intentionally provides neither host mounts nor arbitrary execution.
"""

from __future__ import annotations

import difflib
import hashlib
import io
import re
import stat
import tempfile
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import AuditLogRecord, CodeFile, CodeProposal, CodeWorkspace, Project

MAX_FILE_BYTES = 1_000_000
MAX_WORKSPACE_BYTES = 20_000_000
MAX_FILES = 2000
MAX_CHANGES = 500
MAX_IMPORT_BYTES = 10_000_000
MAX_DIFF_BYTES = 4_000_000
BLOCKED_PARTS = {".git", ".ssh", ".aws", ".azure", ".gnupg", ".venv", "venv", "node_modules", "__pycache__"}
BLOCKED_NAMES = {".npmrc", ".pypirc", ".netrc", "credentials", "credentials.json", "secrets.json", "secrets.yaml", "secrets.yml", "id_rsa", "id_ed25519"}
SECRET_CONTENT = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"
    r"|\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"
    r"|\bAKIA[A-Z0-9]{16}\b|\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}"
    r"|\bxox[baprs]-[A-Za-z0-9-]{15,}"
)


def owned_project(db: Session, project_id: str, username: str) -> Project:
    project = db.query(Project).filter(Project.id == project_id, Project.username == username).first()
    if not project:
        raise HTTPException(404, "Project not found")
    return project


def workspace(db: Session, project_id: str, username: str) -> CodeWorkspace:
    owned_project(db, project_id, username)
    row = db.get(CodeWorkspace, project_id)
    if row is None:
        row = CodeWorkspace(project_id=project_id, revision=0)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        row = db.get(CodeWorkspace, project_id)
    return row


def path_key(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()


def validate_path(path: str) -> str:
    if not isinstance(path, str) or not path or len(path) > 500:
        raise HTTPException(422, "Source path must contain 1–500 characters")
    if path != unicodedata.normalize("NFC", path) or any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise HTTPException(422, "Source path contains unsupported characters")
    if "\\" in path or any(c in path for c in ':*?"<>|'):
        raise HTTPException(422, "Use relative forward-slash source paths")
    parts = path.split("/")
    for part in parts:
        lower = part.casefold()
        if not part or part in {".", ".."} or part != part.strip() or part.endswith("."):
            raise HTTPException(422, "Source path is not canonical")
        if lower in BLOCKED_PARTS or lower in BLOCKED_NAMES:
            raise HTTPException(422, "Private, dependency, or runtime paths are not allowed")
        if (lower.startswith(".env") and lower != ".env.example") or lower.endswith((".pem", ".key", ".p12", ".pfx", ".keystore")):
            raise HTTPException(422, "Credential files cannot be imported or edited")
        if re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", lower):
            raise HTTPException(422, "Reserved device paths are not allowed")
    return path


def validate_content(content: str) -> str:
    if not isinstance(content, str):
        raise HTTPException(422, "Source content must be UTF-8 text")
    try:
        size = len(content.encode("utf-8"))
    except UnicodeEncodeError:
        raise HTTPException(422, "Source content must be valid UTF-8 text") from None
    if size > MAX_FILE_BYTES:
        raise HTTPException(413, "Source file exceeds the 1 MB limit")
    if any(ord(c) < 32 and c not in "\n\r\t" for c in content):
        raise HTTPException(422, "Binary source files are not supported")
    if SECRET_CONTENT.search(content):
        raise HTTPException(422, "Possible credential detected; remove secrets before importing source")
    return content


def file_digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _files(db: Session, project_id: str) -> dict[str, CodeFile]:
    return {row.path_key: row for row in db.query(CodeFile).filter(CodeFile.project_id == project_id).all()}


def _audit(db: Session, username: str, project_id: str, event: str, **details):
    # Audit metadata never includes source, diff text, tokens, or credentials.
    db.add(AuditLogRecord(username=username, event=event, details={"project_id": project_id, **details}))


def metadata(db: Session, project_id: str, username: str) -> dict:
    row = workspace(db, project_id, username)
    files = _files(db, project_id)
    return {
        "project_id": project_id, "revision": row.revision, "storage": "managed_source",
        "file_count": len(files), "size_bytes": sum(f.size_bytes for f in files.values()),
        "capabilities": {"source_editing": True, "zip_import": True, "github_import": True,
                         "terminal": settings.code_execution_enabled,
                         "terminal_mode": "external_isolated_worker_required",
                         "execution_backend": settings.code_execution_backend,
                         "execution_status": "configured_not_verified" if settings.code_execution_enabled else "disabled",
                         "production_commands": "python,python3,pytest",
                         "production_network": False,
                         "os_sandbox": False, "git": False, "host_mount": False},
        "limits": {"file_bytes": MAX_FILE_BYTES, "workspace_bytes": MAX_WORKSPACE_BYTES, "files": MAX_FILES, "changes": MAX_CHANGES, "import_bytes": MAX_IMPORT_BYTES},
    }


def tree(db: Session, project_id: str, username: str) -> dict:
    row = workspace(db, project_id, username)
    entries = {}
    for file in _files(db, project_id).values():
        # Revalidate on output as a defense against unsafe legacy/imported rows.
        validate_path(file.path)
        entries[file.path] = {"path": file.path, "type": "file", "size_bytes": file.size_bytes, "sha256": file.sha256}
        parts = file.path.split("/")
        for i in range(1, len(parts)):
            directory = "/".join(parts[:i])
            entries[directory] = {"path": directory, "type": "directory", "size_bytes": 0, "sha256": None}
    return {"project_id": project_id, "revision": row.revision, "entries": sorted(entries.values(), key=lambda e: (e["path"].casefold(), e["path"])), "truncated": False}


def read_file(db: Session, project_id: str, username: str, path: str) -> dict:
    row = workspace(db, project_id, username)
    key = path_key(validate_path(path))
    file = db.query(CodeFile).filter(CodeFile.project_id == project_id, CodeFile.path_key == key).first()
    if file is None:
        raise HTTPException(404, "Source file not found")
    validate_content(file.content)
    return {"project_id": project_id, "revision": row.revision, "path": file.path, "content": file.content, "sha256": file.sha256, "size_bytes": file.size_bytes}


def materialize_workspace(db: Session, project_id: str, username: str) -> tempfile.TemporaryDirectory:
    """Materialize owned managed source into an isolated temporary directory.

    This is the only filesystem boundary offered to a future command runner:
    callers receive a disposable directory, never the host repository. Paths
    are revalidated and files are written without following links.
    """
    directory = tempfile.TemporaryDirectory(prefix="falcon-code-")
    root = Path(directory.name).resolve()
    workspace(db, project_id, username)
    for file in _files(db, project_id).values():
        relative = validate_path(file.path)
        target = (root / Path(*relative.split("/"))).resolve()
        if root not in target.parents:
            directory.cleanup()
            raise HTTPException(422, "Source path escaped the isolated workspace")
        validate_content(file.content)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(file.content, encoding="utf-8", newline="")
    return directory


def search(db: Session, project_id: str, username: str, query: str, limit: int = 100) -> dict:
    row = workspace(db, project_id, username)
    matches = []
    needle = query.casefold()
    if not needle.strip() or len(query) > 200:
        raise HTTPException(422, "Search query must contain 1–200 characters")
    for file in sorted(_files(db, project_id).values(), key=lambda f: f.path_key):
        validate_path(file.path)
        validate_content(file.content)
        for number, line in enumerate(file.content.splitlines(), 1):
            if needle in line.casefold():
                if len(matches) >= limit:
                    return {"project_id": project_id, "revision": row.revision, "matches": matches, "truncated": True}
                matches.append({"path": file.path, "line": number, "text": line[:1000]})
    return {"project_id": project_id, "revision": row.revision, "matches": matches, "truncated": False}


def _prepare(files: dict[str, CodeFile], changes: list[dict]) -> list[dict]:
    if not changes or len(changes) > MAX_CHANGES:
        raise HTTPException(422, f"Supply between 1 and {MAX_CHANGES} file changes")
    prepared, touched = [], set()
    result = {key: (f.path, f.content) for key, f in files.items()}
    diff_size = 0
    for change in changes:
        operation = change["operation"]
        path = validate_path(change["path"])
        key = path_key(path)
        new_path = change.get("new_path")
        content = change.get("content")
        if key in touched:
            raise HTTPException(422, "A proposal may change each source path only once")
        touched.add(key)
        existing = files.get(key)
        if operation == "create":
            if existing:
                raise HTTPException(409, "Create target already exists")
            if new_path is not None or content is None:
                raise HTTPException(422, "Create requires content and no new_path")
            after = validate_content(content)
            result[key] = (path, after)
        elif operation in {"edit", "delete", "rename"}:
            if not existing:
                raise HTTPException(409, "Change target no longer exists")
            path = existing.path
            validate_content(existing.content)
            if operation == "edit":
                if content is None or new_path is not None:
                    raise HTTPException(422, "Edit requires content and no new_path")
                after = validate_content(content)
                if after == existing.content:
                    raise HTTPException(422, "Edit contains no source change")
                result[key] = (path, after)
            else:
                if content is not None:
                    raise HTTPException(422, "Delete and rename cannot replace source content")
                del result[key]
                after = ""
                if operation == "rename":
                    new_path = validate_path(new_path)
                    new_key = path_key(new_path)
                    if new_key in files or new_key in touched:
                        raise HTTPException(409, "Rename destination already exists or overlaps a change")
                    touched.add(new_key)
                    after = existing.content
                    result[new_key] = (new_path, after)
                elif new_path is not None:
                    raise HTTPException(422, "Delete cannot specify new_path")
        else:
            raise HTTPException(422, "Unsupported source operation")
        before = existing.content if existing else ""
        diff_lines = list(difflib.unified_diff(
            before.splitlines(keepends=True), after.splitlines(keepends=True),
            fromfile=f"a/{path}" if existing else "/dev/null",
            tofile=f"b/{new_path or path}" if operation != "delete" else "/dev/null",
        ))
        added_lines = sum(line.startswith("+") for line in diff_lines[2:])
        removed_lines = sum(line.startswith("-") for line in diff_lines[2:])
        diff = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                       for line in diff_lines)
        if operation == "rename":
            # Unchanged content has no unified hunks, but the path move must
            # remain visible in persisted review evidence.
            diff = f"rename from {path}\nrename to {new_path}\n" + diff
        diff_size += len(diff.encode("utf-8"))
        if diff_size > MAX_DIFF_BYTES:
            raise HTTPException(413, "Proposal diff exceeds 4 MB; split the changes for review")
        prepared.append({
            "operation": operation, "path": path, "new_path": new_path,
            "content": content, "before_sha256": file_digest(before) if existing else None,
            "after_sha256": file_digest(after) if operation != "delete" else None,
            "diff": diff, "added_lines": added_lines,
            "removed_lines": removed_lines,
        })
    keys = set(result)
    if len(result) > MAX_FILES or sum(len(content.encode("utf-8")) for _, content in result.values()) > MAX_WORKSPACE_BYTES:
        raise HTTPException(413, "Source workspace storage limit exceeded")
    for path, _ in result.values():
        parts = path_key(path).split("/")
        if any("/".join(parts[:i]) in keys for i in range(1, len(parts))):
            raise HTTPException(422, "A file cannot also be a parent directory")
    return prepared


def proposal_out(row: CodeProposal, revision: int, *, include_changes: bool = True) -> dict:
    value = {
        "id": row.id, "project_id": row.project_id, "title": row.title,
        "status": row.status, "base_revision": row.base_revision,
        "revision": revision, "applied_revision": row.applied_revision,
        "stale": row.status == "pending" and row.base_revision != revision,
        "change_count": len(row.changes_json),
        "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat(),
        "decided_at": row.decided_at.replace(tzinfo=timezone.utc).isoformat() if row.decided_at else None,
    }
    if include_changes:
        value["changes"] = [{k: v for k, v in change.items() if k != "content"} for change in row.changes_json]
    return value


def create_proposal(db: Session, project_id: str, username: str, title: str, base_revision: int, changes: list[dict]) -> dict:
    workspace(db, project_id, username)
    claimed = db.execute(update(CodeWorkspace).where(CodeWorkspace.project_id == project_id, CodeWorkspace.revision == base_revision).values(updated_at=datetime.now(timezone.utc)))
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Workspace changed; reload the files and prepare a new proposal")
    try:
        prepared = _prepare(_files(db, project_id), changes)
        row = CodeProposal(id=uuid4().hex, project_id=project_id, username=username, title=title.strip(), base_revision=base_revision, status="pending", changes_json=prepared)
        db.add(row)
        _audit(db, username, project_id, "code.proposed", proposal_id=row.id, base_revision=base_revision, change_count=len(prepared))
        db.commit()
        db.refresh(row)
        return proposal_out(row, base_revision)
    except Exception:
        db.rollback()
        raise


def get_proposal(db: Session, project_id: str, username: str, proposal_id: str) -> tuple[CodeWorkspace, CodeProposal]:
    work = workspace(db, project_id, username)
    row = db.query(CodeProposal).filter(CodeProposal.id == proposal_id, CodeProposal.project_id == project_id, CodeProposal.username == username).first()
    if not row:
        raise HTTPException(404, "Change proposal not found")
    return work, row


def decide_proposal(db: Session, project_id: str, username: str, proposal_id: str, *, accept: bool, expected_revision: int | None = None) -> dict:
    work, row = get_proposal(db, project_id, username, proposal_id)
    if row.status != "pending":
        raise HTTPException(409, "Change proposal has already been decided")
    try:
        if accept:
            if expected_revision != row.base_revision:
                raise HTTPException(409, "Approval revision does not match the reviewed proposal")
            claimed = db.execute(update(CodeWorkspace).where(CodeWorkspace.project_id == project_id, CodeWorkspace.revision == row.base_revision).values(revision=CodeWorkspace.revision + 1, updated_at=datetime.now(timezone.utc)))
            if claimed.rowcount != 1:
                raise HTTPException(409, "Workspace changed; this proposal cannot overwrite newer work")
        decided = db.execute(update(CodeProposal).where(CodeProposal.id == row.id, CodeProposal.status == "pending").values(status="accepted" if accept else "rejected", decided_at=datetime.now(timezone.utc), applied_revision=row.base_revision + 1 if accept else None))
        if decided.rowcount != 1:
            raise HTTPException(409, "Change proposal has already been decided")
        if accept:
            files = _files(db, project_id)
            # Revalidate every stored operation and digest before any file mutation.
            prepared = _prepare(files, row.changes_json)
            if any(a["before_sha256"] != b["before_sha256"] or a["after_sha256"] != b["after_sha256"] for a, b in zip(prepared, row.changes_json)):
                raise HTTPException(409, "Source changed since this proposal was reviewed")
            for change in prepared:
                operation, path = change["operation"], change["path"]
                file = files.get(path_key(path))
                if operation == "delete":
                    db.delete(file)
                    continue
                if operation == "rename":
                    file.path = change["new_path"]
                    file.path_key = path_key(file.path)
                    continue
                content = change["content"]
                if operation == "create":
                    file = CodeFile(id=uuid4().hex, project_id=project_id, path=path, path_key=path_key(path))
                    db.add(file)
                file.content = content
                file.sha256 = file_digest(content)
                file.size_bytes = len(content.encode("utf-8"))
        _audit(db, username, project_id, "code.accepted" if accept else "code.rejected", proposal_id=row.id, base_revision=row.base_revision)
        db.commit()
        db.refresh(row)
        db.refresh(work)
        return proposal_out(row, work.revision)
    except Exception:
        db.rollback()
        raise


def zip_changes(data: bytes, files: dict[str, CodeFile], *, strip_root: bool = False) -> list[dict]:
    """Inspect ZIP entries in memory only; never extract paths to the host."""
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "ZIP upload exceeds 10 MB")
    changes, seen, total = [], set(), 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_FILES:
                raise HTTPException(413, "ZIP contains too many entries")
            root_name = None
            if strip_root:
                roots = {entry.filename.split("/", 1)[0] for entry in entries}
                if len(roots) != 1 or not all("/" in entry.filename for entry in entries):
                    raise HTTPException(422, "GitHub archive must have one repository root")
                root_name = validate_path(roots.pop())
            for entry in entries:
                if entry.flag_bits & 1:
                    raise HTTPException(422, "Encrypted ZIP files are not supported")
                if "\x00" in entry.orig_filename:
                    raise HTTPException(422, "ZIP contains a non-canonical path")
                mode = entry.external_attr >> 16
                kind = stat.S_IFMT(mode)
                if kind not in {0, stat.S_IFREG, stat.S_IFDIR} or (kind == stat.S_IFDIR and not entry.is_dir()):
                    raise HTTPException(422, "ZIP links and special files are not allowed")
                entry_path = entry.filename
                if root_name is not None:
                    entry_path = entry_path[len(root_name) + 1:]
                    if not entry_path and entry.is_dir():
                        continue
                path = validate_path(entry_path[:-1] if entry.is_dir() else entry_path)
                key = path_key(path)
                if key in seen:
                    raise HTTPException(422, "ZIP contains duplicate or case-colliding paths")
                seen.add(key)
                if entry.is_dir():
                    continue
                if entry.file_size > MAX_FILE_BYTES or entry.file_size / max(1, entry.compress_size) > 200:
                    raise HTTPException(413, "ZIP entry exceeds source size or compression-ratio limits")
                total += entry.file_size
                if total > MAX_WORKSPACE_BYTES:
                    raise HTTPException(413, "ZIP expanded size exceeds the workspace limit")
                with archive.open(entry) as stream:
                    raw = stream.read(MAX_FILE_BYTES + 1)
                if len(raw) != entry.file_size or len(raw) > MAX_FILE_BYTES:
                    raise HTTPException(413, "ZIP entry size is invalid")
                content = validate_content(raw.decode("utf-8-sig"))
                existing = files.get(key)
                if existing and existing.content == content:
                    continue
                changes.append({"operation": "edit" if existing else "create", "path": path, "content": content})
                if len(changes) > MAX_CHANGES:
                    raise HTTPException(413, "Import changes too many files; split the source archive")
    except (zipfile.BadZipFile, UnicodeDecodeError, RuntimeError, NotImplementedError, OSError):
        raise HTTPException(422, "Upload must be a valid, unencrypted ZIP containing UTF-8 source files") from None
    if not changes:
        raise HTTPException(422, "ZIP contains no source changes")
    return changes


def import_proposal(db: Session, project_id: str, username: str, base_revision: int, data: bytes) -> dict:
    workspace(db, project_id, username)
    return create_proposal(db, project_id, username, "Import source archive", base_revision, zip_changes(data, _files(db, project_id)))


def github_import_proposal(db: Session, project_id: str, username: str, repository: str, ref: str) -> dict:
    from app.services.connector_service import download_github_archive

    work = workspace(db, project_id, username)
    archive = download_github_archive(db, username, repository, ref, MAX_IMPORT_BYTES)
    changes = zip_changes(archive, _files(db, project_id), strip_root=True)
    return create_proposal(db, project_id, username, f"Import {repository}@{ref} from GitHub", work.revision, changes)
