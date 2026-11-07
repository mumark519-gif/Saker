from __future__ import annotations

import os
import tempfile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.capabilities.voice import VoiceCapability
from app.intelligence.multimodal import MultimodalController

router = APIRouter(prefix="/multimodal", tags=["multimodal"])


class MediaRequest(BaseModel):
    media_type: str


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    voice: str = Field(default="alloy", min_length=1, max_length=40)


@router.post("/requirements")
def requirements(req: MediaRequest, current_user: str = Depends(get_current_user)):
    return MultimodalController().requirements(req.media_type)


@router.post("/transcribe")
def transcribe(file: UploadFile = File(...), current_user: str = Depends(get_current_user)):
    suffix = os.path.splitext(file.filename or "audio.webm")[1] or ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file.file.read())
        path = tmp.name
    try:
        result = VoiceCapability().transcribe(path)
        return {"text": result.get("text", "")}
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


@router.post("/speak")
def speak(body: SpeechRequest, current_user: str = Depends(get_current_user)):
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
    path = tmp.name
    tmp.close()
    try:
        VoiceCapability().synthesize(body.text, path, voice=body.voice)
        return FileResponse(
            path,
            media_type="audio/mpeg",
            filename="falcon-response.mp3",
            background=__import__("starlette.background", fromlist=["BackgroundTask"]).BackgroundTask(
                lambda: os.unlink(path) if os.path.exists(path) else None
            ),
        )
    except Exception as exc:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise HTTPException(503, f"Voice synthesis is unavailable: {exc}") from exc
