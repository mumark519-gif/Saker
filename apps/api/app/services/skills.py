from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from uuid import UUID

from app.services.files import project_root

SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9\-_]{1,63}$")
SLASH_RE = re.compile(r"(?:^|\s)/([a-z0-9][a-z0-9\-_]{1,63})\b", re.I)

BUNDLED_SKILL_BODIES: dict[str, str] = {
    "bugbot": """# bugbot

> Review changes for correctness, security, and missing regression tests.

## Steps
1. Inspect the git diff or the most relevant changed files.
2. Trace each finding to a concrete code path and report severity.
3. Suggest the smallest fix and a focused verification test.
4. Do not edit files in review mode.
""",
    "code-review": """# code-review

> Review diffs for bugs, security issues, and missing tests.

## Steps
1. Inspect changed files and surrounding context.
2. Flag correctness, security, and missing tests.
3. Suggest minimal fixes; only edit when mode allows and tools confirm.
""",
    "test-gen": """# test-gen

> Generate focused unit tests for the active file or selection.

## Steps
1. Read the target module and existing test layout.
2. Add focused unit tests near existing conventions.
3. Run tests via tools when Agent/Debug mode allows.
""",
    "debug": """# debug

> Diagnose failures from logs and stack traces with tool-backed verification.

## Steps
1. Reproduce or locate the failing signal (log, test, traceback).
2. Inspect related files with tools.
3. Apply the smallest verified fix; re-run checks when possible.
""",
    "plan": """# plan

> Produce an implementation plan without editing files.

## Steps
1. Inspect the relevant project areas.
2. Write a numbered plan with risks and verification steps.
3. Do not edit files in plan mode.
""",
    "ask": """# ask

> Answer questions using read-only tools only.

## Steps
1. Inspect files with read/search tools.
2. Answer clearly; do not edit files.
""",
    "explain": """# explain

> Explain the mentioned file or selection in plain language.

## Steps
1. Read the @mentioned files or selection.
2. Summarize purpose, flow, and risks.
3. Suggest next steps without editing unless mode allows.
""",
}

BUNDLED_SKILLS: list[dict[str, Any]] = [
    {
        "id": "bugbot",
        "name": "bugbot",
        "source": "bundled",
        "description": "Diff-first bug, security, and regression review.",
        "invoke": "/bugbot",
    },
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
    {
        "id": "ask",
        "name": "ask",
        "source": "bundled",
        "description": "Read-only Q&A with tools.",
        "invoke": "/ask",
    },
    {
        "id": "explain",
        "name": "explain",
        "source": "bundled",
        "description": "Explain a file or selection.",
        "invoke": "/explain",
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


def load_skill_body(project_id: UUID | None, name: str) -> str | None:
    key = name.strip().lstrip("/").lower()
    if not key:
        return None
    if project_id is not None:
        path = _skills_dir(project_id) / key / "SKILL.md"
        if path.is_file():
            return path.read_text(encoding="utf-8", errors="replace").strip()
    return BUNDLED_SKILL_BODIES.get(key)


def parse_slash_invokes(text: str) -> list[str]:
    return [m.group(1).lower() for m in SLASH_RE.finditer(text or "")]


def resolve_skills_for_prompt(project_id: UUID | None, text: str = "", explicit: list[str] | None = None) -> str:
    names: list[str] = []
    for n in explicit or []:
        if n and n not in names:
            names.append(n.lstrip("/").lower())
    for n in parse_slash_invokes(text):
        if n not in names:
            names.append(n)
    bodies: list[str] = []
    for name in names[:4]:
        body = load_skill_body(project_id, name)
        if body:
            bodies.append(body[:6000])
    return "\n\n---\n\n".join(bodies)


def mode_hint_from_slash(text: str) -> str | None:
    invokes = parse_slash_invokes(text)
    if "plan" in invokes:
        return "plan"
    if "debug" in invokes:
        return "debug"
    if "code-review" in invokes or "review" in invokes:
        return "review"
    if "ask" in invokes:
        return "ask"
    return None
