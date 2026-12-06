from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.services.files import project_root, resolve_safe


def _checkpoint_root(project_id: uuid.UUID, task_id: uuid.UUID) -> Path:
    root = project_root(project_id) / ".saker" / "checkpoints" / str(task_id)
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_file_checkpoint(project_id: uuid.UUID, task_id: uuid.UUID, rel_path: str, content: str | None) -> None:
    root = _checkpoint_root(project_id, task_id)
    safe = rel_path.replace("\\", "/").lstrip("/")
    target = root / "files" / safe
    target.parent.mkdir(parents=True, exist_ok=True)
    if content is None:
        target.write_text("__SAKER_MISSING__", encoding="utf-8")
    else:
        target.write_text(content, encoding="utf-8")
    meta_path = root / "meta.json"
    meta = {"task_id": str(task_id), "updated_at": datetime.now(timezone.utc).isoformat(), "files": []}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    files = set(meta.get("files") or [])
    files.add(safe)
    meta["files"] = sorted(files)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def list_checkpoints(project_id: uuid.UUID) -> list[dict]:
    base = project_root(project_id) / ".saker" / "checkpoints"
    if not base.exists():
        return []
    out = []
    for path in sorted(base.iterdir(), reverse=True):
        if not path.is_dir():
            continue
        meta_path = path / "meta.json"
        meta = {"task_id": path.name, "files": []}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        out.append(meta)
    return out


def _restore_one(project_id: uuid.UUID, root: Path, rel: str) -> dict | None:
    snap = root / "files" / rel
    if not snap.exists():
        return None
    raw = snap.read_text(encoding="utf-8")
    from app.services import bridge

    if bridge.is_local(project_id):  # the file lives on the person's computer
        from app.services import files as file_service

        if raw == "__SAKER_MISSING__":
            try:
                file_service.delete_path(project_id, rel)
            except Exception:  # noqa: BLE001
                pass
            return {"path": rel, "action": "deleted"}
        file_service.write_file(project_id, rel, raw)
        return {"path": rel, "action": "restored"}
    target = resolve_safe(project_id, rel)
    if raw == "__SAKER_MISSING__":
        if target.exists() and target.is_file():
            target.unlink()
        return {"path": rel, "action": "deleted"}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(raw, encoding="utf-8")
    return {"path": rel, "action": "restored"}


def restore_checkpoint(project_id: uuid.UUID, task_id: uuid.UUID, path: str | None = None) -> dict:
    root = _checkpoint_root(project_id, task_id)
    meta_path = root / "meta.json"
    if not meta_path.exists():
        raise FileNotFoundError("Checkpoint not found")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    files = meta.get("files") or []
    if path:
        safe = path.replace("\\", "/").lstrip("/")
        if safe not in files:
            # still try restore if snapshot exists
            files = [safe]
        else:
            files = [safe]
    restored = []
    for rel in files:
        item = _restore_one(project_id, root, rel)
        if item:
            restored.append(item)
    if path and not restored:
        raise FileNotFoundError(f"No checkpoint for path {path}")
    return {"task_id": str(task_id), "restored": restored}


def accept_checkpoint(project_id: uuid.UUID, task_id: uuid.UUID, path: str | None = None) -> dict:
    """Keep current file contents — drop snapshot(s) so Reject can no longer undo them."""
    root = _checkpoint_root(project_id, task_id)
    meta_path = root / "meta.json"
    if not meta_path.exists():
        raise FileNotFoundError("Checkpoint not found")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    files = list(meta.get("files") or [])
    accepted: list[str] = []
    if path:
        safe = path.replace("\\", "/").lstrip("/")
        targets = [safe]
    else:
        targets = list(files)
    remaining = set(files)
    for rel in targets:
        snap = root / "files" / rel
        if snap.exists():
            try:
                snap.unlink()
            except OSError:
                pass
        remaining.discard(rel)
        accepted.append(rel)
    meta["files"] = sorted(remaining)
    meta["accepted"] = sorted(set(meta.get("accepted") or []) | set(accepted))
    meta["updated_at"] = datetime.now(timezone.utc).isoformat()
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"task_id": str(task_id), "accepted": accepted, "remaining": meta["files"]}
