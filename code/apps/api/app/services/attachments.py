"""What the model actually sees of an attached file: images as images, PDFs and text files as their text.

Attachments are uploaded first (services/uploads.py); requests then refer to them by path.
"""

from __future__ import annotations

import base64
import io
import uuid
from pathlib import Path

from app.config import get_settings
from app.services.files import resolve_safe

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
MAX_IMAGE = 5 * 1024 * 1024
MAX_TEXT_CHARS = 60_000
MAX_FILES = 10


def _locate(user_id: uuid.UUID, project_id: uuid.UUID | None, path: str) -> Path | None:
    path = (path or "").strip()
    if not path:
        return None
    try:
        if project_id is not None and "/" in path:
            target = resolve_safe(project_id, path)
            return target if target.is_file() else None
        root = (get_settings().workspace_path / "_uploads" / str(user_id)).resolve()
        target = (root / Path(path).name).resolve()
        return target if target.is_file() and target.parent == root else None
    except Exception:  # noqa: BLE001
        return None


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    parts = []
    for i, page in enumerate(reader.pages[:60]):
        parts.append(f"[page {i + 1}]\n{page.extract_text() or ''}")
        if sum(len(p) for p in parts) > MAX_TEXT_CHARS:
            break
    return "\n".join(parts)


def load(user_id: uuid.UUID, project_id: uuid.UUID | None, paths: list[str]) -> tuple[str, list[dict[str, str]]]:
    """Returns (text to add to the message, images for the model)."""
    blocks: list[str] = []
    images: list[dict[str, str]] = []
    for raw in paths[:MAX_FILES]:
        target = _locate(user_id, project_id, raw)
        name = Path(raw).name
        if target is None:
            blocks.append(f"[{name}: couldn't be opened]")
            continue
        data = target.read_bytes()
        ext = target.suffix.lower()
        if ext in IMAGE_TYPES:
            if len(data) > MAX_IMAGE:
                blocks.append(f"[{name}: image too large to look at]")
                continue
            images.append({"media_type": IMAGE_TYPES[ext], "data": base64.b64encode(data).decode(), "name": name})
            blocks.append(f"[{name}: image attached]")
        elif ext == ".pdf":
            try:
                text = _pdf_text(data)
            except Exception:  # noqa: BLE001
                text = ""
            blocks.append(f"<file name=\"{name}\">\n{text[:MAX_TEXT_CHARS] or '(no readable text in this PDF)'}\n</file>")
        else:
            if b"\x00" in data[:4096]:
                blocks.append(f"[{name}: a binary file Saker can't read as text]")
                continue
            text = data.decode("utf-8", errors="replace")
            blocks.append(f"<file name=\"{name}\">\n{text[:MAX_TEXT_CHARS]}\n</file>")
    text = ("\n\nAttached files:\n" + "\n\n".join(blocks)) if blocks else ""
    return text, images
