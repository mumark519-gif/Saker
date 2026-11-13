from __future__ import annotations

import difflib


def unified_diff(path: str, before: str, after: str, *, context: int = 3) -> str:
    before_lines = before.splitlines(keepends=True)
    after_lines = after.splitlines(keepends=True)
    diff = difflib.unified_diff(
        before_lines,
        after_lines,
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
        n=context,
    )
    return "".join(diff)


def apply_replacement(content: str, old: str, new: str, *, replace_all: bool = False) -> tuple[str, int]:
    if not old:
        raise ValueError("old_string is required")
    count = content.count(old)
    if count == 0:
        raise ValueError("old_string not found in file")
    if count > 1 and not replace_all:
        raise ValueError("old_string found multiple times; set replace_all or provide more context")
    if replace_all:
        return content.replace(old, new), count
    return content.replace(old, new, 1), 1
