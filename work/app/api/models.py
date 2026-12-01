from __future__ import annotations

from fastapi import APIRouter

from app.model.runtime import runtime

router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
def list_models():
    return runtime.status()


@router.get("/status")
def model_status():
    return runtime.status()
