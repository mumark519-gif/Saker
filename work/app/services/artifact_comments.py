"""Comments on artifacts, like Claude Docs: comment on a part (or the whole thing), reply, resolve.

Ask Saker in a comment and it starts a task that reads the artifact and changes it with edit_document (a new
version you can go back to). When that task finishes, Saker's answer shows up as a reply in the same thread.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import ArtifactComment, EditableArtifact, WorkJob
from app.services.editable_artifact_service import owned

MAX_COMMENTS = 500
DONE = {"completed", "failed", "cancelled"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def out(row: ArtifactComment) -> dict[str, Any]:
    return {"id": row.id, "parent_id": row.parent_id, "author": row.author, "quote": row.quote, "body": row.body,
            "version": row.version, "resolved": bool(row.resolved), "job_id": row.job_id,
            "working": False,  # list_for and add fill this in
            "created_at": row.created_at.isoformat() if row.created_at else None}


def _answer(job: WorkJob) -> str:
    from app.services import agent_loop

    transcript = agent_loop.state(job).get("transcript") or []
    last_user = max((i for i, e in enumerate(transcript) if e.get("type") == "user"), default=-1)
    text = "\n\n".join(str(e.get("text") or "") for e in transcript[last_user + 1:] if e.get("type") == "text").strip()
    if text:
        return text[:4000]
    if job.status == "failed":
        return "I couldn't finish this change. Open the task to see what happened."
    if job.status == "cancelled":
        return "The change was stopped."
    return "Done."


def _settle(db: Session, artifact: EditableArtifact, rows: list[ArtifactComment]) -> list[ArtifactComment]:
    """Post Saker's reply under each comment whose task has finished (once)."""
    replied = {r.parent_id for r in rows if r.author == "saker" and r.parent_id}
    added = []
    for row in rows:
        if not row.job_id or row.id in replied:
            continue
        job = db.get(WorkJob, row.job_id)
        if job is None or job.status not in DONE:
            continue
        db.refresh(artifact)
        reply = ArtifactComment(id=uuid4().hex, artifact_id=artifact.id, username=artifact.username, parent_id=row.id,
                                author="saker", quote="", body=_answer(job), version=artifact.current_version,
                                created_at=_now())
        db.add(reply)
        added.append(reply)
    if added:
        db.commit()
    return rows + added


def list_for(db: Session, username: str, artifact_id: str) -> list[dict[str, Any]]:
    artifact = owned(db, username, artifact_id)
    rows = (db.query(ArtifactComment).filter(ArtifactComment.artifact_id == artifact.id)
            .order_by(ArtifactComment.created_at).limit(MAX_COMMENTS).all())
    rows = _settle(db, artifact, rows)
    replied = {r.parent_id for r in rows if r.author == "saker" and r.parent_id}
    result = []
    for row in rows:
        item = out(row)
        item["working"] = bool(row.job_id) and row.id not in replied
        result.append(item)
    return result


def _goal(artifact: EditableArtifact, quote: str, body: str) -> str:
    part = f"\n\nThe comment is on this part:\n\"\"\"\n{quote[:3000]}\n\"\"\"" if quote else ""
    return (f"A comment on my {artifact.kind} \"{artifact.title}\" (id {artifact.id}) asks you to do this:\n\n{body}{part}\n\n"
            "Read it with read_document, then change it with edit_document. Change only what the comment asks for, "
            "keep everything else exactly as it is, and prefer a targeted change (find and replace). "
            "Then reply in one or two sentences saying what you changed, like a reply to a comment.")


def add(db: Session, username: str, artifact_id: str, body: str, *, quote: str = "", parent_id: str | None = None,
        ask_saker: bool = False) -> dict[str, Any]:
    from app.services import agent_loop, work_usage

    artifact = owned(db, username, artifact_id)
    body = (body or "").strip()
    if not body:
        raise HTTPException(422, "Write a comment first.")
    if parent_id:
        parent = db.get(ArtifactComment, parent_id)
        if parent is None or parent.artifact_id != artifact.id:
            raise HTTPException(404, "That comment is gone.")
        parent_id = parent.parent_id or parent.id  # threads are one level deep
    if db.query(ArtifactComment).filter(ArtifactComment.artifact_id == artifact.id).count() >= MAX_COMMENTS:
        raise HTTPException(409, "This has as many comments as it can hold. Resolve or delete some first.")
    row = ArtifactComment(id=uuid4().hex, artifact_id=artifact.id, username=username, parent_id=parent_id,
                          author="person", quote=(quote or "").strip()[:4000], body=body[:8000],
                          version=artifact.current_version, created_at=_now())
    if ask_saker:
        try:
            work_usage.require_task_available(db, username)
        except PermissionError as exc:
            raise HTTPException(429, str(exc)) from exc
        thread_quote = row.quote
        if parent_id and not thread_quote:
            thread_quote = db.get(ArtifactComment, parent_id).quote
        from app.services.chrome_link import _panel_project

        job = agent_loop.create(db, username, artifact.project_id or _panel_project(db, username), _goal(artifact, thread_quote, body),
                                title=f"Comment on {artifact.title}"[:120])
        row.job_id = job.id
    db.add(row)
    db.commit()
    item = out(row)
    item["working"] = bool(row.job_id)
    return item


def _mine(db: Session, username: str, artifact_id: str, comment_id: str) -> ArtifactComment:
    artifact = owned(db, username, artifact_id)
    row = db.get(ArtifactComment, comment_id)
    if row is None or row.artifact_id != artifact.id:
        raise HTTPException(404, "That comment is gone.")
    return row


def resolve(db: Session, username: str, artifact_id: str, comment_id: str, resolved: bool) -> dict[str, Any]:
    row = _mine(db, username, artifact_id, comment_id)
    root = row if row.parent_id is None else db.get(ArtifactComment, row.parent_id)
    root.resolved = bool(resolved)
    db.commit()
    return out(root)


def delete(db: Session, username: str, artifact_id: str, comment_id: str) -> None:
    row = _mine(db, username, artifact_id, comment_id)
    db.query(ArtifactComment).filter(ArtifactComment.parent_id == row.id).delete()
    db.delete(row)
    db.commit()
