"""How command output is shaped before the agent or the terminal panel sees it.

Every place that runs a command (Docker sandbox, cloud computer, sandbox fleet,
Saker Connect) keeps the end of long output, because that's where errors and
test summaries are. When something is cut, the text says so, so the agent
knows it isn't looking at everything.
"""
from __future__ import annotations

from typing import Any

OUTPUT_LIMIT = 20_000


def as_text(value: Any) -> str:
    """Output as a string, whatever the runner handed back (str, bytes or None)."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def clip(value: Any, limit: int = OUTPUT_LIMIT) -> tuple[str, bool]:
    """Keep the last ``limit`` characters and say how much was cut. Returns (text, was_cut)."""
    text = as_text(value)
    if len(text) <= limit:
        return text, False
    cut = len(text) - limit
    return f"[{cut:,} earlier characters cut; showing the last {limit:,}]\n" + text[-limit:], True


def timeout_note(seconds: int | float | None) -> str:
    after = f" after {int(seconds)} seconds" if seconds else ""
    return (f"The command was stopped{after} because it took too long. The output above is what it printed "
            "before that. For a dev server or watcher, run it with background=true and read its log instead.")
