from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import (
    AuditLogRecord,
    EditableArtifact,
    EditableArtifactVersion,
    Project,
)

ALLOWED_KINDS = frozenset({"document", "report", "memo", "code", "website", "sheet", "slides", "board", "motion"})
LIVE_KINDS = frozenset({"sheet", "slides", "board", "motion"})  # JSON content, edited in their own editors (live_files.py)
MAX_CONTENT_BYTES = 2 * 1024 * 1024


def _validate_content(content: str) -> str:
    value = str(content)
    if len(value.encode("utf-8")) > MAX_CONTENT_BYTES:
        raise HTTPException(413, "Artifact content exceeds the 2 MiB limit.")
    return value


def _project(db: Session, username: str, project_id: str | None) -> str | None:
    if project_id and not (db.query(Project).filter(Project.id == project_id, Project.username == username).first()):
        raise HTTPException(404, "Project not found.")
    return project_id


def owned(db: Session, username: str, artifact_id: str) -> EditableArtifact:
    row = (
        db.query(EditableArtifact)
        .filter(EditableArtifact.id == artifact_id, EditableArtifact.username == username)
        .first()
    )
    if not row:
        raise HTTPException(404, "Artifact not found.")
    return row


def serialize(row: EditableArtifact) -> dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "title": row.title,
        "kind": row.kind,
        "content": row.content,
        "current_version": row.current_version,
        "shared": bool(getattr(row, "share_token", None)),
        "share_path": f"/p/{row.share_token}" if getattr(row, "share_token", None) else None,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def create(
    db: Session,
    username: str,
    *,
    title: str,
    kind: str,
    content: str,
    project_id: str | None,
    persist: bool = True,
    artifact_id: str | None = None,
) -> EditableArtifact:
    kind = kind.strip().lower()
    if kind not in ALLOWED_KINDS:
        raise HTTPException(422, "Unsupported editable artifact kind.")
    if kind in LIVE_KINDS:
        from app.services import live_files

        content = live_files.normalize(kind, content or live_files.starter(kind))
    now = datetime.now(timezone.utc)
    row = EditableArtifact(
        id=artifact_id or uuid4().hex,
        username=username,
        project_id=_project(db, username, project_id),
        title=title.strip(),
        kind=kind,
        content=_validate_content(content),
        current_version=1,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.add(
        EditableArtifactVersion(
            id=uuid4().hex,
            artifact_id=row.id,
            username=username,
            version=1,
            content=row.content,
            created_at=now,
        )
    )
    db.add(
        AuditLogRecord(
            username=username,
            event="artifact.created",
            details={"artifact_id": row.id, "kind": kind, "project_id": project_id},
        )
    )
    if persist:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return row


def save(
    db: Session,
    username: str,
    artifact_id: str,
    *,
    title: str,
    content: str,
    project_id: str | None,
    expected_version: int,
) -> EditableArtifact:
    current = owned(db, username, artifact_id)
    if current.kind in LIVE_KINDS:
        from app.services import live_files

        content = live_files.normalize(current.kind, content)
    next_version = expected_version + 1
    now = datetime.now(timezone.utc)
    changed = db.execute(
        update(EditableArtifact)
        .where(
            EditableArtifact.id == artifact_id,
            EditableArtifact.username == username,
            EditableArtifact.current_version == expected_version,
        )
        .values(
            title=title.strip(),
            content=_validate_content(content),
            project_id=_project(db, username, project_id),
            current_version=next_version,
            updated_at=now,
        )
    ).rowcount
    if not changed:
        db.rollback()
        raise HTTPException(409, "Artifact changed since it was opened. Reload before saving.")
    db.add(
        EditableArtifactVersion(
            id=uuid4().hex,
            artifact_id=artifact_id,
            username=username,
            version=next_version,
            content=content,
            created_at=now,
        )
    )
    db.add(
        AuditLogRecord(
            username=username,
            event="artifact.saved",
            details={"artifact_id": artifact_id, "version": next_version},
        )
    )
    db.commit()
    return owned(db, username, artifact_id)


def rename(db: Session, username: str, artifact_id: str, title: str) -> EditableArtifact:
    """A new name only. The version stays, so an editor that is open keeps saving."""
    if not title.strip():
        raise HTTPException(422, "Give it a name.")
    row = owned(db, username, artifact_id)
    row.title = title.strip()
    db.commit()
    db.refresh(row)
    return row


def versions(db: Session, username: str, artifact_id: str) -> list[EditableArtifactVersion]:
    owned(db, username, artifact_id)
    return (
        db.query(EditableArtifactVersion)
        .filter(
            EditableArtifactVersion.artifact_id == artifact_id,
            EditableArtifactVersion.username == username,
        )
        .order_by(EditableArtifactVersion.version.desc())
        .all()
    )


def restore(
    db: Session,
    username: str,
    artifact_id: str,
    version: int,
    expected_version: int,
) -> EditableArtifact:
    row = owned(db, username, artifact_id)
    snapshot = (
        db.query(EditableArtifactVersion)
        .filter(
            EditableArtifactVersion.artifact_id == artifact_id,
            EditableArtifactVersion.username == username,
            EditableArtifactVersion.version == version,
        )
        .first()
    )
    if not snapshot:
        raise HTTPException(404, "Artifact version not found.")
    return save(
        db,
        username,
        artifact_id,
        title=row.title,
        content=snapshot.content,
        project_id=row.project_id,
        expected_version=expected_version,
    )


def delete(db: Session, username: str, artifact_id: str) -> None:
    row = owned(db, username, artifact_id)
    db.query(EditableArtifactVersion).filter(
        EditableArtifactVersion.artifact_id == artifact_id,
        EditableArtifactVersion.username == username,
    ).delete()
    db.add(
        AuditLogRecord(
            username=username,
            event="artifact.deleted",
            details={"artifact_id": artifact_id},
        )
    )
    db.delete(row)
    db.commit()
