from __future__ import annotations

import html
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.capabilities.image_generation import ImageGenerationCapability, ImageGenerationError
from app.capabilities.presentations import PresentationCapability
from app.capabilities.spreadsheets import SpreadsheetCapability
from app.database import get_db
from app.models import EditableArtifact
from app.services.artifact_storage import artifact_metadata, generated_root, user_artifact_root
from app.services.editable_artifact_service import (
    create as create_editable,
)
from app.services.editable_artifact_service import (
    delete as delete_editable,
)
from app.services.editable_artifact_service import (
    owned as owned_editable,
)
from app.services.editable_artifact_service import (
    rename as rename_editable,
)
from app.services.editable_artifact_service import (
    restore as restore_editable,
)
from app.services.editable_artifact_service import (
    save as save_editable,
)
from app.services.editable_artifact_service import (
    serialize as serialize_editable,
)
from app.services.editable_artifact_service import (
    versions as artifact_versions,
)

router = APIRouter(prefix="/artifacts", tags=["artifacts"])

GENERATED_ROOT = generated_root()


def user_root(username: str) -> Path:
    """Backward-compatible alias for older artifact capabilities."""

    return user_artifact_root(username)


class ImageRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=10000)
    size: Literal["1024x1024", "1536x1024", "1024x1536"] = "1024x1024"
    quality: Literal["auto", "low", "medium", "high"] = "auto"


class PresentationSlide(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=10000)


class PresentationRequest(BaseModel):
    slides: list[PresentationSlide] = Field(min_length=1, max_length=100)
    approved: bool = False


class EditableArtifactCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    kind: str = Field(default="document", max_length=30)
    content: str = Field(default="", max_length=2 * 1024 * 1024)
    project_id: str | None = None


class EditableArtifactUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(max_length=2 * 1024 * 1024)
    project_id: str | None = None
    expected_version: int = Field(ge=1)


class ArtifactRename(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class ArtifactRestoreRequest(BaseModel):
    version: int = Field(ge=1)
    expected_version: int = Field(ge=1)


@router.get("")
def list_artifacts(current_user: str = Depends(get_current_user)):
    root = user_root(current_user)
    items = []
    for path in sorted(root.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not path.is_file():
            continue
        items.append(artifact_metadata(path))
    return {"artifacts": items}


@router.post("/image")
def generate_image(body: ImageRequest, current_user: str = Depends(get_current_user)):
    path = user_root(current_user) / f"{uuid.uuid4().hex}.png"
    try:
        result = ImageGenerationCapability().generate(
            body.prompt, output_path=str(path), size=body.size, quality=body.quality
        )
        # Capability internals include the absolute server path used to write
        # the file. Never expose that path (or a temporary provider URL) to a
        # client; the owned download route is the only public locator.
        return {
            **artifact_metadata(path),
            "status": result.get("status"),
            "provider": result.get("provider"),
            "model": result.get("model"),
        }
    except ImageGenerationError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/editable")
def list_editable_artifacts(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(EditableArtifact)
        .filter(EditableArtifact.username == current_user)
        .order_by(EditableArtifact.updated_at.desc())
        .limit(200)
        .all()
    )
    return {"artifacts": [serialize_editable(row) for row in rows]}


@router.post("/editable", status_code=201)
def create_editable_artifact(
    body: EditableArtifactCreate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_editable(
        create_editable(
            db,
            current_user,
            title=body.title,
            kind=body.kind,
            content=body.content,
            project_id=body.project_id,
        )
    )


@router.get("/editable/{artifact_id}")
def get_editable_artifact(
    artifact_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_editable(owned_editable(db, current_user, artifact_id))


@router.put("/editable/{artifact_id}")
def save_editable_artifact(
    artifact_id: str,
    body: EditableArtifactUpdate,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_editable(
        save_editable(
            db,
            current_user,
            artifact_id,
            title=body.title,
            content=body.content,
            project_id=body.project_id,
            expected_version=body.expected_version,
        )
    )


@router.patch("/editable/{artifact_id}")
def rename_editable_artifact(
    artifact_id: str,
    body: ArtifactRename,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_editable(rename_editable(db, current_user, artifact_id, body.title))


@router.get("/editable/{artifact_id}/versions")
def list_editable_versions(
    artifact_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {
        "versions": [
            {"version": row.version, "content": row.content, "created_at": row.created_at}
            for row in artifact_versions(db, current_user, artifact_id)
        ]
    }


@router.post("/editable/{artifact_id}/restore")
def restore_editable_artifact(
    artifact_id: str,
    body: ArtifactRestoreRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_editable(
        restore_editable(
            db,
            current_user,
            artifact_id,
            body.version,
            body.expected_version,
        )
    )


@router.get("/editable/{artifact_id}/export/{export_format}")
def export_editable_artifact(
    artifact_id: str,
    export_format: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = owned_editable(db, current_user, artifact_id)
    safe_name = "".join(character for character in row.title if character.isalnum() or character in "-_ ").strip()
    safe_name = safe_name[:80] or "falcon-artifact"
    if row.kind == "motion":
        from app.services import motion

        if export_format != "mp4":
            raise HTTPException(422, "Download a video as mp4.")
        try:
            film = motion.export_mp4(row.content, row.title)
        except motion.ExportError as exc:
            raise HTTPException(503, str(exc)) from exc
        return Response(film, media_type="video/mp4",
                        headers={"Content-Disposition": f'attachment; filename="{safe_name}.mp4"'})
    if row.kind in {"sheet", "slides", "board"}:
        from app.services import live_files

        files = {
            ("sheet", "xlsx"): (lambda: live_files.export_xlsx(row.content), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("sheet", "csv"): (lambda: live_files.export_csv(row.content).encode(), "text/csv; charset=utf-8"),
            ("slides", "pptx"): (lambda: live_files.export_pptx(row.content, row.title), "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
            ("board", "svg"): (lambda: live_files.board_svg(row.content).encode(), "image/svg+xml"),
        }
        made = files.get((row.kind, export_format))
        if made is None:
            raise HTTPException(422, {"sheet": "Download a spreadsheet as xlsx or csv.", "slides": "Download a deck as pptx.",
                                      "board": "Download a whiteboard as svg."}[row.kind])
        build, media = made
        return Response(build(), media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="{safe_name}.{export_format}"'})
    if export_format == "md":
        return Response(
            row.content,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.md"'},
        )
    if export_format == "html":
        document = f"<!doctype html><meta charset='utf-8'><title>{html.escape(row.title)}</title><pre>{html.escape(row.content)}</pre>"
        return Response(
            document,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.html"'},
        )
    if export_format == "docx":
        from docx import Document

        path = user_root(current_user) / f"{row.id}-v{row.current_version}.docx"
        document = Document()
        document.add_heading(row.title, level=0)
        for line in row.content.splitlines():
            stripped = line.strip()
            if stripped.startswith("### "):
                document.add_heading(stripped[4:], level=3)
            elif stripped.startswith("## "):
                document.add_heading(stripped[3:], level=2)
            elif stripped.startswith("# "):
                document.add_heading(stripped[2:], level=1)
            elif stripped.startswith("- "):
                document.add_paragraph(stripped[2:], style="List Bullet")
            else:
                document.add_paragraph(line)
        document.save(path)
        return FileResponse(path, filename=f"{safe_name}.docx")
    raise HTTPException(422, "Supported editable artifact exports are md, html and docx.")


@router.delete("/editable/{artifact_id}", status_code=204)
def delete_editable_artifact(
    artifact_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delete_editable(db, current_user, artifact_id)
    return Response(status_code=204)


@router.get("/{filename}/preview")
def preview_artifact(filename: str, current_user: str = Depends(get_current_user)):
    """A look inside a file Saker made, for the side panel: a small page (no scripts) or how to show it natively."""
    from fastapi.responses import HTMLResponse

    from app.services import file_preview

    path = (user_root(current_user) / Path(filename).name).resolve()
    if user_root(current_user) not in path.parents or not path.is_file():
        raise HTTPException(404, "Artifact not found")
    kind = file_preview.kind_of(path)
    if kind != "page":
        return {"kind": kind}
    try:
        page = file_preview.page(path)
    except Exception as exc:  # noqa: BLE001 - a damaged file: say so, the download still works
        raise HTTPException(422, "Saker couldn't show this file here. Download it to open it.") from exc
    return HTMLResponse(page, headers={"Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'",
                                       "Cache-Control": "no-store"})


@router.get("/{filename}")
def download_artifact(filename: str, current_user: str = Depends(get_current_user)):
    path = (user_root(current_user) / Path(filename).name).resolve()
    if user_root(current_user) not in path.parents or not path.is_file():
        raise HTTPException(404, "Artifact not found")
    return FileResponse(path)


@router.post("/presentation")
def create_presentation(body: PresentationRequest, current_user: str = Depends(get_current_user)):
    if not body.approved:
        raise HTTPException(409, "Explicit approval is required before creating a presentation.")
    path = user_root(current_user) / f"{uuid.uuid4().hex}.pptx"
    try:
        PresentationCapability().create([s.model_dump() for s in body.slides], str(path), approved=True)
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc
    return artifact_metadata(path)


@router.post("/spreadsheet/inspect")
def inspect_spreadsheet(file: UploadFile = File(...), current_user: str = Depends(get_current_user)):
    suffix = Path(file.filename or "data.csv").suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xlsm"}:
        raise HTTPException(400, "Upload CSV, XLSX or XLSM.")
    temp = user_root(current_user) / f"{uuid.uuid4().hex}{suffix}"
    temp.write_bytes(file.file.read())
    try:
        return SpreadsheetCapability().inspect(str(temp))
    finally:
        temp.unlink(missing_ok=True)


# ---------------------------------------------------------------- comments

class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    quote: str = Field(default="", max_length=4000)
    parent_id: str | None = Field(default=None, max_length=32)
    ask_saker: bool = False


class CommentResolve(BaseModel):
    resolved: bool


@router.get("/editable/{artifact_id}/comments")
def list_comments(artifact_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import artifact_comments

    return {"comments": artifact_comments.list_for(db, current_user, artifact_id)}


@router.post("/editable/{artifact_id}/comments", status_code=201)
def add_comment(artifact_id: str, body: CommentCreate, current_user: str = Depends(get_current_user),
                db: Session = Depends(get_db)):
    from app.enterprise.billing.service import require_feature_http
    from app.services import artifact_comments

    if body.ask_saker:
        require_feature_http(db, current_user, "work")
    return artifact_comments.add(db, current_user, artifact_id, body.body, quote=body.quote, parent_id=body.parent_id,
                                 ask_saker=body.ask_saker)


@router.patch("/editable/{artifact_id}/comments/{comment_id}")
def resolve_comment(artifact_id: str, comment_id: str, body: CommentResolve, current_user: str = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    from app.services import artifact_comments

    return artifact_comments.resolve(db, current_user, artifact_id, comment_id, body.resolved)


@router.delete("/editable/{artifact_id}/comments/{comment_id}", status_code=204)
def delete_comment(artifact_id: str, comment_id: str, current_user: str = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    from app.services import artifact_comments

    artifact_comments.delete(db, current_user, artifact_id, comment_id)
    return Response(status_code=204)
