from __future__ import annotations

import uuid

from app.services.files import project_root


def load_project_rules(project_id: uuid.UUID) -> str:
    root = project_root(project_id)
    candidates = [
        root / ".kernel" / "rules.md",
        root / "KERNEL.md",
        root / "AGENTS.md",
    ]
    chunks: list[str] = []
    for path in candidates:
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                chunks.append(f"# Rules from {path.name}\n{text}")
    return "\n\n".join(chunks)
