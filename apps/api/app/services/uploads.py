from __future__ import annotations

import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import get_settings
from app.services.files import project_root, resolve_safe

SAFE_NAME = re.compile(r"^[A-Za-z0-9._\- ]{1,180}$")
MAX_BYTES = 8 * 1024 * 1024


def _user_upload_root(user_id: uuid.UUID) -> Path:
    root = get_settings().workspace_path / "_uploads" / str(user_id)
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


async def save_upload(
    *,
    user_id: uuid.UUID,
    file: UploadFile,
    project_id: uuid.UUID | None = None,
) -> dict:
    raw_name = (file.filename or "upload.bin").replace("\\", "/").split("/")[-1]
    if not SAFE_NAME.match(raw_name):
        raise HTTPException(status_code=400, detail="Invalid filename")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 8MB limit")
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")

    if project_id:
        dest_dir = project_root(project_id) / ".kernel" / "uploads"
        dest_dir.mkdir(parents=True, exist_ok=True)
        # ensure path confinement
        dest = resolve_safe(project_id, f".kernel/uploads/{raw_name}")
        rel = f".kernel/uploads/{raw_name}"
    else:
        dest_dir = _user_upload_root(user_id)
        dest = dest_dir / f"{uuid.uuid4().hex[:8]}_{raw_name}"
        rel = str(dest.relative_to(get_settings().workspace_path)).replace("\\", "/")

    dest.write_bytes(data)
    return {
        "ok": True,
        "path": rel if project_id else dest.name,
        "absolute_key": rel,
        "name": raw_name,
        "bytes": len(data),
        "content_type": file.content_type or "application/octet-stream",
        "project_id": str(project_id) if project_id else None,
    }
