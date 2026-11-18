from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import User
from app.services.uploads import save_upload

router = APIRouter(prefix="/api/uploads", tags=["uploads"])


@router.post("")
async def upload_file(
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    pid: uuid.UUID | None = None
    if project_id:
        pid = uuid.UUID(project_id)
        owned_project(db, user, pid)
    return await save_upload(user_id=user.id, file=file, project_id=pid)
