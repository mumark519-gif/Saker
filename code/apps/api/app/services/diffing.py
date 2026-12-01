from __future__ import annotations

import difflib
from typing import Any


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


def list_change_hunks(before: str, after: str) -> list[dict[str, Any]]:
    """Non-equal SequenceMatcher opcodes as reviewable hunks (Cursor-style)."""
    a = before.splitlines(keepends=True)
    b = after.splitlines(keepends=True)
    sm = difflib.SequenceMatcher(None, a, b)
    hunks: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        hunks.append(
            {
                "index": len(hunks),
                "tag": tag,
                "before": "".join(a[i1:i2]),
                "after": "".join(b[j1:j2]),
                "a_start": i1,
                "a_end": i2,
                "b_start": j1,
                "b_end": j2,
            }
        )
    return hunks


def merge_hunks(before: str, after: str, *, reject_indices: set[int] | None = None) -> str:
    """Rebuild file: reject listed hunks (use before), keep others (use after)."""
    reject = reject_indices or set()
    a = before.splitlines(keepends=True)
    b = after.splitlines(keepends=True)
    sm = difflib.SequenceMatcher(None, a, b)
    out: list[str] = []
    hunk_i = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.extend(a[i1:i2])
            continue
        if hunk_i in reject:
            out.extend(a[i1:i2])
        else:
            out.extend(b[j1:j2])
        hunk_i += 1
    return "".join(out)


def apply_hunk_action(before: str, after: str, hunk_index: int, action: str) -> tuple[str, str]:
    """Keep or reject a single hunk.

    Returns ``(content_to_write, new_before_baseline)``.
    - reject: rewrite content without that hunk; before baseline unchanged
    - keep: disk stays as ``after``; fold the kept hunk into ``before`` so
      remaining hunks = still-unreviewed diffs (and UI can refresh)
    """
    hunks = list_change_hunks(before, after)
    if hunk_index < 0 or hunk_index >= len(hunks):
        raise ValueError(f"hunk_index {hunk_index} out of range (0..{len(hunks) - 1})")
    act = (action or "").lower().strip()
    if act == "reject":
        merged = merge_hunks(before, after, reject_indices={hunk_index})
        return merged, before
    if act == "keep":
        others = set(range(len(hunks))) - {hunk_index}
        new_before = merge_hunks(before, after, reject_indices=others)
        return after, new_before
    raise ValueError("action must be 'keep' or 'reject'")