"""Images and videos made by Saker: where it goes beyond Claude, which can't generate either.

- create_image: OpenAI's GPT Image (gpt-image-2.5-sunburst by default; SAKER_IMAGE_MODEL to change). Makes a new image
  from a prompt, or edits photos the person attached (or ones made earlier in the task).
- create_video: Google's Gemini Omni Flash (gemini-omni-1.1-flash; SAKER_VIDEO_MODEL to change) through the Gemini
  API. Text to video with sound, a photo brought to life, or an edit of a short clip (10 seconds or less).
  Only offered when GOOGLE_API_KEY is set.

Results are stored like any file Saker makes: they show in the task and in Artifacts, ready to download.
"""
from __future__ import annotations

import base64
import mimetypes
import os
import time
import uuid
from pathlib import Path
from typing import Any

import requests

from app.core.settings import settings

IMAGE_MODEL = os.getenv("SAKER_IMAGE_MODEL", "gpt-image-2.5-sunburst")
VIDEO_MODEL = os.getenv("SAKER_VIDEO_MODEL", "gemini-omni-1.1-flash")
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
IMAGE_SIZES = {"square": "1024x1024", "landscape": "1536x1024", "portrait": "1024x1536"}
# What one result costs us at list price, counted toward the person's plan (adjust if prices change).
IMAGE_COST_USD = float(os.getenv("SAKER_IMAGE_COST_USD", "0.08"))
VIDEO_COST_USD = {"720p": float(os.getenv("SAKER_VIDEO_COST_720P_USD", "2.00")),
                  "1080p": float(os.getenv("SAKER_VIDEO_COST_1080P_USD", "3.00")),
                  "4k": float(os.getenv("SAKER_VIDEO_COST_4K_USD", "5.00"))}
MAX_INPUT_BYTES = 20 * 1024 * 1024
VIDEO_WAIT_SECONDS = 600
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".m4v"}


class MediaError(Exception):
    """Something the model should hear in plain words (and can work around)."""


def images_available() -> bool:
    return bool(settings.openai_api_key)


def video_available() -> bool:
    return bool(settings.google_api_key)


def _store(username: str, name: str, data: bytes) -> dict[str, Any]:
    from app.services.artifact_storage import artifact_metadata, user_artifact_root

    suffix = Path(name).suffix.lower()[:10] or ".bin"
    stored = user_artifact_root(username) / f"{uuid.uuid4().hex}{suffix}"
    stored.write_bytes(data)
    meta = artifact_metadata(stored)
    return {"id": meta["artifact_id"], "title": name, "kind": meta["type"], "url": meta["download"], "size": len(data)}


def _name(prompt: str, suffix: str, given: str | None) -> str:
    base = (given or "").strip() or "-".join(prompt.lower().split()[:6]) or "saker"
    base = "".join(c if c.isalnum() or c in " -_" else "" for c in base).strip().replace(" ", "-")[:60] or "saker"
    return base if base.lower().endswith(suffix) else f"{base}{suffix}"


def _read(path: str, allowed: set[str]) -> tuple[bytes, str]:
    p = Path(path)
    if p.suffix.lower() not in allowed:
        raise MediaError(f"{p.name} isn't a file this can use (it needs {', '.join(sorted(allowed))}).")
    data = p.read_bytes()
    if len(data) > MAX_INPUT_BYTES:
        raise MediaError(f"{p.name} is too big to use here (20 MB at most).")
    return data, mimetypes.guess_type(p.name)[0] or "application/octet-stream"


def create_image(username: str, prompt: str, *, shape: str = "square", transparent: bool = False,
                 edit: list[tuple[str, str]] | None = None, name: str | None = None) -> tuple[dict[str, Any], float]:
    """Make (or edit) one image. Returns the stored file and what it cost."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise MediaError("Describe the image first.")
    if not images_available():
        raise MediaError("Image making isn't switched on for this Saker server.")
    from openai import OpenAI

    client = OpenAI(api_key=settings.openai_api_key, timeout=180, max_retries=1)
    size = IMAGE_SIZES.get(shape, IMAGE_SIZES["square"])
    extra: dict[str, Any] = {"background": "transparent"} if transparent else {}
    try:
        if edit:
            files = []
            for label, path in edit[:4]:
                data, mime = _read(path, IMAGE_SUFFIXES)
                files.append((label, data, mime))
            result = client.images.edit(model=IMAGE_MODEL, image=files if len(files) > 1 else files[0], prompt=prompt,
                                        size=size, **extra)
        else:
            result = client.images.generate(model=IMAGE_MODEL, prompt=prompt, size=size, **extra)
    except MediaError:
        raise
    except Exception as exc:  # noqa: BLE001 - say it plainly; the model can rephrase or try again
        text = str(exc).lower()
        if "safety" in text or "moderation" in text or "policy" in text:
            raise MediaError("The image service refused that request. Describe it another way.") from exc
        raise MediaError("The image service didn't answer. Try again in a moment.") from exc
    item = (getattr(result, "data", None) or [None])[0]
    b64 = getattr(item, "b64_json", None) if item is not None else None
    if not b64:
        raise MediaError("The image service sent nothing back. Try again.")
    file = _store(username, _name(prompt, ".png", name), base64.b64decode(b64))
    return file, IMAGE_COST_USD


def _gemini(method: str, url: str, **kwargs) -> requests.Response:
    headers = {"x-goog-api-key": settings.google_api_key or "", **kwargs.pop("headers", {})}
    return requests.request(method, url, headers=headers, timeout=kwargs.pop("timeout", 60), **kwargs)


def _video_bytes(content: dict) -> bytes:
    if content.get("data"):
        return base64.b64decode(content["data"])
    uri = str(content.get("uri") or "")
    if not uri:
        raise MediaError("The video service sent nothing back. Try again.")
    deadline = time.monotonic() + VIDEO_WAIT_SECONDS
    while True:  # large results arrive as a file that becomes ready a little later
        info = _gemini("GET", uri)
        state = (info.json() if info.ok else {}).get("state", "ACTIVE")
        if state == "ACTIVE":
            break
        if state == "FAILED" or time.monotonic() > deadline:
            raise MediaError("The video didn't finish. Try again, maybe with a simpler description.")
        time.sleep(5)
    got = _gemini("GET", f"{uri}:download", params={"alt": "media"}, timeout=300, allow_redirects=True)
    if not got.ok:
        raise MediaError("The video couldn't be downloaded. Try again.")
    return got.content


def create_video(username: str, prompt: str, *, shape: str = "landscape", quality: str = "720p",
                 start_from: tuple[str, str] | None = None, name: str | None = None) -> tuple[dict[str, Any], float]:
    """Make a video with sound from a prompt, bring a photo to life, or edit a short clip. Returns file and cost."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise MediaError("Describe the video first.")
    if not video_available():
        raise MediaError("Video making isn't switched on for this Saker server.")
    quality = quality if quality in VIDEO_COST_USD else "720p"
    parts: list[dict[str, Any]] = []
    if start_from:
        label, path = start_from
        suffix = Path(label).suffix.lower()
        if suffix in VIDEO_SUFFIXES:
            data, mime = _read(path, VIDEO_SUFFIXES)
            parts.append({"type": "video", "mime_type": mime, "data": base64.b64encode(data).decode()})
        else:
            data, mime = _read(path, IMAGE_SUFFIXES)
            parts.append({"type": "image", "mime_type": mime, "data": base64.b64encode(data).decode()})
    body = {"model": VIDEO_MODEL, "background": False,
            "input": [*parts, {"type": "text", "text": prompt}] if parts else prompt,
            "response_format": {"type": "video", "aspect_ratio": "9:16" if shape == "portrait" else "16:9",
                                "resolution": quality, "delivery": "uri"}}
    try:
        reply = _gemini("POST", f"{GEMINI_BASE}/interactions", json=body, timeout=VIDEO_WAIT_SECONDS)
    except requests.RequestException as exc:
        raise MediaError("The video service didn't answer. Try again in a moment.") from exc
    data = reply.json() if reply.headers.get("content-type", "").startswith("application/json") else {}
    if not reply.ok:
        message = str((data.get("error") or {}).get("message") or "").lower()
        if "safety" in message or "policy" in message or "blocked" in message:
            raise MediaError("The video service refused that request. Describe it another way.")
        if reply.status_code in (401, 403):
            raise MediaError("The video service isn't allowed for this Saker server's Google key.")
        raise MediaError("The video service couldn't make that. Try again or describe it differently.")
    video = next((c for step in data.get("steps") or [] if step.get("type") == "model_output"
                  for c in step.get("content") or [] if c.get("type") == "video"), None)
    if video is None:
        raise MediaError("The video service sent no video back. Describe it differently and try again.")
    file = _store(username, _name(prompt, ".mp4", name), _video_bytes(video))
    return file, VIDEO_COST_USD[quality]
