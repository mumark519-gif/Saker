from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.services.files import project_root, resolve_safe


def _checkpoint_root(project_id: uuid.UUID, task_id: uuid.UUID) -> Path:
    root = project_root(project_id) / ".kernel" / "checkpoints" / str(task_id)
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_file_checkpoint(project_id: uuid.UUID, task_id: uuid.UUID, rel_path: str, content: str | None) -> None:
    root = _checkpoint_root(project_id, task_id)
    safe = rel_path.replace("\\", "/").lstrip("/")
    target = root / "files" / safe
    target.parent.mkdir(parents=True, exist_ok=True)
    if content is None:
        target.write_text("__KERNEL_MISSING__", encoding="utf-8")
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
    base = project_root(project_id) / ".kernel" / "checkpoints"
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


def restore_checkpoint(project_id: uuid.UUID, task_id: uuid.UUID) -> dict:
    root = _checkpoint_root(project_id, task_id)
    meta_path = root / "meta.json"
    if not meta_path.exists():
        raise FileNotFoundError("Checkpoint not found")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    restored = []
    for rel in meta.get("files") or []:
        snap = root / "files" / rel
        if not snap.exists():
            continue
        raw = snap.read_text(encoding="utf-8")
        target = resolve_safe(project_id, rel)
        if raw == "__KERNEL_MISSING__":
            if target.exists() and target.is_file():
                target.unlink()
            restored.append({"path": rel, "action": "deleted"})
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(raw, encoding="utf-8")
            restored.append({"path": rel, "action": "restored"})
    return {"task_id": str(task_id), "restored": restored}
