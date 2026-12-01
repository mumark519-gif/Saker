from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import ROOT, get_settings


def artifacts_root() -> Path:
    settings = get_settings()
    path = Path(settings.artifacts_root)
    if not path.is_absolute():
        path = ROOT / path
    path.mkdir(parents=True, exist_ok=True)
    return path


def task_artifact_dir(task_id: uuid.UUID) -> Path:
    path = artifacts_root() / str(task_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_task_summary(task_id: uuid.UUID, payload: dict[str, Any]) -> Path:
    path = task_artifact_dir(task_id) / "summary.json"
    data = {**payload, "saved_at": datetime.now(timezone.utc).isoformat()}
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def cleanup_expired_artifacts(*, max_age_days: int = 14) -> int:
    root = artifacts_root()
    removed = 0
    cutoff = datetime.now(timezone.utc).timestamp() - (max_age_days * 86400)
    for child in root.iterdir():
        if not child.is_dir():
            continue
        try:
            if child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed
