from __future__ import annotations

import uuid

from app.services.files import project_root


def load_project_rules(project_id: uuid.UUID) -> str:
    root = project_root(project_id)
    candidates = [
        root / ".kernel" / "rules.md",
        root / "KERNEL.md",
        root / "AGENTS.md",
        root / "CLAUDE.md",
        root / ".cursor" / "rules",
    ]
    chunks: list[str] = []
    for path in candidates:
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                chunks.append(f"# Rules from {path.name}\n{text}")
        elif path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and child.suffix.lower() in {".md", ".mdc", ".txt"}:
                    text = child.read_text(encoding="utf-8", errors="replace").strip()
                    if text:
                        rel = child.relative_to(root).as_posix()
                        chunks.append(f"# Rules from {rel}\n{text[:4000]}")
    return "\n\n".join(chunks)


def read_rules_file(project_id: uuid.UUID) -> dict:
    path = project_root(project_id) / ".kernel" / "rules.md"
    if not path.is_file():
        return {"path": ".kernel/rules.md", "content": "", "exists": False}
    return {
        "path": ".kernel/rules.md",
        "content": path.read_text(encoding="utf-8", errors="replace"),
        "exists": True,
    }


def write_rules_file(project_id: uuid.UUID, content: str) -> dict:
    path = project_root(project_id) / ".kernel" / "rules.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return {"ok": True, "path": ".kernel/rules.md"}
