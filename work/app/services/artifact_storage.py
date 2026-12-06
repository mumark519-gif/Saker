"""Shared, user-isolated storage helpers for generated Saker artifacts."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Sequence

from app.core.settings import settings


def generated_root() -> Path:
    """Return the configured local root for generated artifacts."""

    root = (Path(settings.file_storage_path).parent / "generated").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def user_artifact_root(username: str) -> Path:
    """Return a stable, non-identifying artifact directory for one user."""

    normalized = str(username or "").strip()
    if not normalized:
        raise ValueError("A username is required for artifact storage.")
    root = (generated_root() / uuid.uuid5(uuid.NAMESPACE_DNS, normalized).hex).resolve()
    if generated_root() not in root.parents:
        raise ValueError("Invalid artifact storage path.")
    root.mkdir(parents=True, exist_ok=True)
    return root


def artifact_metadata(path: Path) -> dict[str, object]:
    """Describe a generated artifact using the public API contract."""

    suffix = path.suffix.lower()
    kind = {
        ".png": "image",
        ".jpg": "image",
        ".jpeg": "image",
        ".webp": "image",
        ".gif": "image",
        ".mp4": "video",
        ".mov": "video",
        ".m4v": "video",
        ".webm": "video",
        ".mp3": "audio",
        ".wav": "audio",
        ".m4a": "audio",
        ".pptx": "presentation",
        ".xlsx": "spreadsheet",
        ".xlsm": "spreadsheet",
        ".csv": "spreadsheet",
        ".pdf": "document",
        ".docx": "document",
        ".md": "document",
    }.get(suffix, "file")
    return {
        "artifact_id": path.stem,
        "name": path.name,
        "type": kind,
        "size_bytes": path.stat().st_size,
        "created_at": path.stat().st_mtime,
        "download": f"/api/v1/artifacts/{path.name}",
    }


def store_generated_artifacts(paths: Sequence[Path], username: str) -> dict[str, str]:
    """Persist a batch of generated files, rolling back partial S3 uploads."""

    backend = str(settings.file_storage_backend).lower()
    if backend == "local":
        return {}
    if backend != "s3":
        raise RuntimeError(f"Unsupported file storage backend: {backend}")
    if not settings.s3_bucket:
        raise RuntimeError("FALCON_S3_BUCKET is required for S3 storage")
    import boto3

    owner = uuid.uuid5(uuid.NAMESPACE_DNS, username).hex
    prefix = settings.s3_prefix.strip("/")
    batch_id = uuid.uuid4().hex
    client = boto3.client("s3", region_name=settings.aws_region)
    uploaded: dict[str, str] = {}
    try:
        for path in paths:
            key = "/".join(part for part in (prefix, "generated", owner, batch_id, path.name) if part)
            client.upload_file(
                str(path), settings.s3_bucket, key,
                ExtraArgs={"ServerSideEncryption": "AES256"},
            )
            uploaded[path.name] = key
    except Exception as exc:
        rollback_failed = False
        for key in reversed(list(uploaded.values())):
            try:
                client.delete_object(Bucket=settings.s3_bucket, Key=key)
            except Exception:
                rollback_failed = True
        if rollback_failed:
            raise RuntimeError("Generated artifact upload failed and S3 rollback was incomplete") from exc
        raise
    return uploaded


def fetch_generated_artifact(key: str, target: Path, username: str, filename: str) -> None:
    """Materialize one owned S3 artifact into a temporary local file."""

    if not settings.s3_bucket:
        raise RuntimeError("FALCON_S3_BUCKET is required for S3 storage")
    _require_owned_generated_key(key, username, filename)
    import boto3

    boto3.client("s3", region_name=settings.aws_region).download_file(
        settings.s3_bucket, key, str(target)
    )


def delete_generated_artifact(key: str, username: str, filename: str) -> None:
    """Remove only an exact generated object belonging to this user."""
    if not settings.s3_bucket:
        raise RuntimeError("FALCON_S3_BUCKET is required for S3 storage")
    _require_owned_generated_key(key, username, filename)
    import boto3

    boto3.client("s3", region_name=settings.aws_region).delete_object(
        Bucket=settings.s3_bucket, Key=key
    )


def _require_owned_generated_key(key: str, username: str, filename: str) -> None:
    if Path(filename).name != filename or not filename:
        raise ValueError("Invalid generated artifact filename")
    owner = uuid.uuid5(uuid.NAMESPACE_DNS, username).hex
    parts = key.split("/")
    legacy_key = len(parts) >= 3 and parts[-3:] == ["generated", owner, filename]
    batched_key = (
        len(parts) >= 4
        and parts[-4] == "generated"
        and parts[-3] == owner
        and re.fullmatch(r"[0-9a-f]{32}", parts[-2]) is not None
        and parts[-1] == filename
    )
    if not legacy_key and not batched_key:
        raise ValueError("Generated artifact does not belong to this owner")
