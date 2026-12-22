from __future__ import annotations

import base64
import fnmatch
import os
import re
import shutil
import uuid
from pathlib import Path

from fastapi import HTTPException

from app.config import get_settings

SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "dist", "build", ".next", ".saker"}  # .saker: undo checkpoints, internal


# ---- Projects on the person's computer (Saker Connect): the same calls, answered by their machine.

def _bridge():  # imported lazily to keep this module light
    from app.services import bridge

    return bridge


def _local(project_id: uuid.UUID) -> bool:
    return _bridge().is_local(project_id)


def _clean(rel_path: str) -> str:
    """Same path rules as on the server: relative, inside the folder, no '..'."""
    if not rel_path or rel_path.strip() != rel_path:
        raise HTTPException(status_code=400, detail="Invalid path")
    normalized = rel_path.replace("\\", "/").lstrip("/")
    if ".." in Path(normalized).parts or normalized.startswith("~") or ":" in normalized.split("/")[0]:
        raise HTTPException(status_code=400, detail="Path traversal blocked")
    return normalized


def project_root(project_id: uuid.UUID) -> Path:
    root = get_settings().workspace_path / str(project_id)
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def resolve_safe(project_id: uuid.UUID, rel_path: str) -> Path:
    if not rel_path or rel_path.strip() != rel_path:
        raise HTTPException(status_code=400, detail="Invalid path")
    normalized = rel_path.replace("\\", "/").lstrip("/")
    if ".." in Path(normalized).parts or normalized.startswith("~"):
        raise HTTPException(status_code=400, detail="Path traversal blocked")
    base = project_root(project_id)
    target = (base / normalized).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Path outside workspace") from exc
    return target


def ensure_seed_files(project_id: uuid.UUID, name: str) -> None:
    root = project_root(project_id)
    readme = root / "README.md"
    if not readme.exists():
        readme.write_text(f"# {name}\n\nSaker Code project workspace.\n", encoding="utf-8")
    main_py = root / "src" / "main.py"
    if not main_py.exists():
        main_py.parent.mkdir(parents=True, exist_ok=True)
        main_py.write_text('def main() -> None:\n    print("hello from Saker Code")\n\n\nif __name__ == "__main__":\n    main()\n', encoding="utf-8")
    rules = root / ".saker" / "rules.md"
    if not rules.exists():
        rules.parent.mkdir(parents=True, exist_ok=True)
        rules.write_text(
            "# Saker project rules\n\n"
            "- Prefer small, verified edits.\n"
            "- Do not invent APIs or dependencies.\n"
            "- Run tests when available before claiming success.\n"
            "- Keep secrets out of source files.\n",
            encoding="utf-8",
        )
    launch = root / ".saker" / "launch.json"
    if not launch.exists():
        launch.parent.mkdir(parents=True, exist_ok=True)
        launch.write_text(
            '{\n'
            '  "version": "0.2.0",\n'
            '  "configurations": [\n'
            '    {\n'
            '      "name": "Python: main",\n'
            '      "type": "python",\n'
            '      "request": "launch",\n'
            '      "program": "src/main.py",\n'
            '      "args": []\n'
            '    }\n'
            '  ]\n'
            '}\n',
            encoding="utf-8",
        )


def list_tree(project_id: uuid.UUID) -> list[dict]:
    if _local(project_id):
        return _bridge().call(project_id, "tree", {})
    base = project_root(project_id)
    entries: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        rel_dir = Path(dirpath).resolve().relative_to(base).as_posix()
        if rel_dir == ".":
            rel_dir = ""
        for name in sorted(dirnames):
            path = f"{rel_dir}/{name}".lstrip("/")
            entries.append({"path": path, "type": "dir"})
        for name in sorted(filenames):
            path = f"{rel_dir}/{name}".lstrip("/")
            entries.append({"path": path, "type": "file"})
    return entries


def read_file(project_id: uuid.UUID, rel_path: str) -> str:
    if _local(project_id):
        return _bridge().call(project_id, "read", {"path": _clean(rel_path)})
    target = resolve_safe(project_id, rel_path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    if target.stat().st_size > 2_000_000:
        raise HTTPException(status_code=413, detail="File too large")
    return target.read_text(encoding="utf-8", errors="replace")


def write_file(project_id: uuid.UUID, rel_path: str, content: str) -> None:
    if _local(project_id):
        _bridge().call(project_id, "write", {"path": _clean(rel_path), "content": content})
        return
    target = resolve_safe(project_id, rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def delete_path(project_id: uuid.UUID, rel_path: str, *, recursive: bool = False) -> None:
    if _local(project_id):
        _bridge().call(project_id, "delete", {"path": _clean(rel_path), "recursive": recursive})
        return
    target = resolve_safe(project_id, rel_path)
    if target == project_root(project_id):
        raise HTTPException(status_code=400, detail="Invalid path")
    if target.is_file():
        target.unlink()
    elif target.is_dir():
        if recursive:
            shutil.rmtree(target)
            return
        if any(target.iterdir()):
            raise HTTPException(status_code=400, detail="Directory is not empty")
        target.rmdir()
    else:
        raise HTTPException(status_code=404, detail="Path not found")


MAX_RAW = 10_000_000


def read_raw(project_id: uuid.UUID, rel_path: str) -> bytes:
    """A picture or other file that isn't text, for previews."""
    if _local(project_id):
        try:
            data = _bridge().call(project_id, "read_b64", {"path": _clean(rel_path)})
        except HTTPException as exc:
            if "Unknown request" in str(exc.detail):
                raise HTTPException(status_code=409, detail="Update Saker for desktop to preview this file.") from exc
            raise
        return base64.b64decode(data or "")
    target = resolve_safe(project_id, rel_path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    if target.stat().st_size > MAX_RAW:
        raise HTTPException(status_code=413, detail="File too large")
    return target.read_bytes()


def write_raw(project_id: uuid.UUID, rel_path: str, data: bytes) -> None:
    """Save an uploaded file as it is, whatever kind it is."""
    if _local(project_id):
        try:
            _bridge().call(project_id, "write_b64", {"path": _clean(rel_path), "data": base64.b64encode(data).decode()})
        except HTTPException as exc:
            if "Unknown request" not in str(exc.detail):
                raise
            try:  # apps before 1.4 save text only
                write_file(project_id, rel_path, data.decode("utf-8"))
            except UnicodeDecodeError:
                raise HTTPException(status_code=409, detail="Update Saker for desktop to add this kind of file.") from exc
        return
    target = resolve_safe(project_id, rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def mkdir(project_id: uuid.UUID, rel_path: str) -> None:
    if _local(project_id):
        _bridge().call(project_id, "mkdir", {"path": _clean(rel_path)})
        return
    target = resolve_safe(project_id, rel_path)
    if target.exists() and not target.is_dir():
        raise HTTPException(status_code=400, detail="Path exists and is not a directory")
    target.mkdir(parents=True, exist_ok=True)


def rename_path(project_id: uuid.UUID, from_path: str, to_path: str) -> None:
    if _local(project_id):
        _bridge().call(project_id, "rename", {"from": _clean(from_path), "to": _clean(to_path)})
        return
    src = resolve_safe(project_id, from_path)
    dst = resolve_safe(project_id, to_path)
    if not src.exists():
        raise HTTPException(status_code=404, detail="Source path not found")
    if dst.exists():
        raise HTTPException(status_code=409, detail="Destination already exists")
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)


def search_files(project_id: uuid.UUID, query: str, limit: int = 50) -> list[dict]:
    if _local(project_id):
        return _bridge().call(project_id, "search", {"query": query, "limit": limit})
    base = project_root(project_id)
    hits: list[dict] = []
    q = query.lower()
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            path = Path(dirpath) / name
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if q not in text.lower() and q not in name.lower():
                continue
            rel = path.resolve().relative_to(base).as_posix()
            line_no = 0
            snippet = ""
            for i, line in enumerate(text.splitlines(), start=1):
                if q in line.lower():
                    line_no = i
                    snippet = line.strip()[:240]
                    break
            hits.append({"path": rel, "line": line_no, "snippet": snippet})
            if len(hits) >= limit:
                return hits
    return hits


# ---- Search as an editor does it: every match, with case, whole word, regular expressions and file filters.

def _pattern(query: str, case: bool, word: bool, regex: bool) -> re.Pattern[str]:
    body = query if regex else re.escape(query)
    if regex and re.search(r"\([^()]*[+*][^()]*\)[+*{]", query):  # (a+)+ style patterns can run for ever
        raise HTTPException(status_code=400, detail="That pattern repeats inside a repeat. Simplify it and try again.")
    if word:
        body = rf"(?<!\w)(?:{body})(?!\w)"
    try:
        return re.compile(body, 0 if case else re.IGNORECASE)
    except re.error as exc:
        raise HTTPException(status_code=400, detail="That isn't a valid regular expression.") from exc


def _wanted(rel: str, include: str, exclude: str) -> bool:
    def hit(globs: str) -> bool:
        for g in (x.strip().lstrip("./").rstrip("/") for x in globs.split(",")):
            if g and (fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(rel, f"*/{g}") or fnmatch.fnmatch(rel, f"{g}/*")
                      or fnmatch.fnmatch(rel, g.replace("**/", ""))):
                return True
        return False
    return (not include.strip() or hit(include)) and not (exclude.strip() and hit(exclude))


def find_all(project_id: uuid.UUID, query: str, *, case: bool = False, word: bool = False, regex: bool = False,
             include: str = "", exclude: str = "", limit: int = 2000) -> dict:
    pat = _pattern(query, case, word, regex)
    if _local(project_id):
        args = {"query": query, "case": case, "word": word, "regex": regex, "include": include, "exclude": exclude,
                "limit": limit, "all": True}
        hits = [h for h in _bridge().call(project_id, "search", args) if h.get("line") and _wanted(h["path"], include, exclude)]
        # Apps before 1.4 return the first match in each file, trimmed: say so instead of hiding the rest.
        return {"hits": hits[:limit], "truncated": len(hits) >= limit, "first_only": bool(hits) and "col" not in hits[0]}
    base = project_root(project_id)
    hits: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(base).as_posix()
            if not _wanted(rel, include, exclude):
                continue
            try:
                if path.is_symlink() or path.stat().st_size > 1_000_000:
                    continue
                data = path.read_bytes()
            except OSError:
                continue
            if b"\0" in data[:4096]:
                continue
            for i, line in enumerate(data.decode("utf-8", "replace").splitlines(), start=1):
                for m in pat.finditer(line[:5000]):
                    if m.end() == m.start():
                        continue
                    start = max(0, m.start() - 60)
                    hits.append({"path": rel, "line": i, "col": m.start() + 1, "length": m.end() - m.start(),
                                 "snippet": line[start:start + 300], "at": m.start() - start})
                    if len(hits) >= limit:
                        return {"hits": hits, "truncated": True, "first_only": False}
    return {"hits": hits, "truncated": False, "first_only": False}


def replace_all(project_id: uuid.UUID, paths: list[str], query: str, replacement: str, *, case: bool = False,
                word: bool = False, regex: bool = False) -> dict:
    """Replace every match in these files. In a regular expression, $1 is the first group, as in VS Code."""
    pat = _pattern(query, case, word, regex)
    template = re.sub(r"\$(\d+|&)", lambda m: "\\g<0>" if m.group(1) == "&" else f"\\g<{m.group(1)}>", replacement.replace("\\", "\\\\")) if regex else None
    done, count = [], 0
    for rel in paths[:500]:
        text = read_file(project_id, rel)
        if "\ufffd" in text:  # not plain UTF-8: writing it back would damage it
            continue
        try:
            new, n = pat.subn(template if template is not None else (lambda _m: replacement), text)
        except (re.error, IndexError) as exc:
            raise HTTPException(status_code=400, detail="The replacement uses a group the search doesn't have.") from exc
        if n:
            write_file(project_id, rel, new)
            done.append(rel)
            count += n
    return {"files": done, "count": count}
