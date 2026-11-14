from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from uuid import UUID

from app.services.files import project_root

SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9\-_]{1,63}$")

BUNDLED_SKILLS: list[dict[str, Any]] = [
    {
        "id": "code-review",
        "name": "code-review",
        "source": "bundled",
        "description": "Review diffs for bugs, security issues, and missing tests.",
        "invoke": "/code-review",
    },
    {
        "id": "test-gen",
        "name": "test-gen",
        "source": "bundled",
        "description": "Generate focused unit tests for the active file or selection.",
        "invoke": "/test-gen",
    },
    {
        "id": "debug",
        "name": "debug",
        "source": "bundled",
        "description": "Diagnose failures from logs and stack traces with tool-backed verification.",
        "invoke": "/debug",
    },
    {
        "id": "plan",
        "name": "plan",
        "source": "bundled",
        "description": "Produce an implementation plan without editing files.",
        "invoke": "/plan",
    },
]


def _skills_dir(project_id: UUID) -> Path:
    path = project_root(project_id) / ".kernel" / "skills"
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_project_skills(project_id: UUID) -> list[dict[str, Any]]:
    out = [dict(s) for s in BUNDLED_SKILLS]
    root = _skills_dir(project_id)
    for skill_md in root.glob("*/SKILL.md"):
        name = skill_md.parent.name
        body = skill_md.read_text(encoding="utf-8", errors="replace")
        desc = next((ln[2:].strip() for ln in body.splitlines() if ln.startswith("> ")), "")
        if not desc:
            desc = next((ln.strip() for ln in body.splitlines() if ln.strip() and not ln.startswith("#")), "")
        out.append(
            {
                "id": f"project:{name}",
                "name": name,
                "source": "project",
                "description": desc[:240],
                "invoke": f"/{name}",
                "path": str(skill_md.relative_to(project_root(project_id))).replace("\\", "/"),
            }
        )
    return out


def write_project_skill(project_id: UUID, name: str, content: str) -> dict[str, Any]:
    if not SKILL_NAME_RE.match(name):
        raise ValueError("Invalid skill name")
    path = _skills_dir(project_id) / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not content.strip().startswith("#"):
        content = f"# {name}\n\n{content}"
    path.write_text(content, encoding="utf-8")
    return {"ok": True, "name": name, "path": f".kernel/skills/{name}/SKILL.md"}
