"""Run a round's read-only tool calls at the same time.

Models often ask for several reads in one step: three files, two web searches, a search and a page. Run one after
another, each waits for the one before it, so a round of web searches or reads from a connected computer takes the sum
of their times. These calls change nothing, so the ones at the start of a round (before any call that writes, runs a
command or needs a yes) run together, and the agent loop then uses their results in the original order.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

# Tools that only read. look_at_page shares one browser per project and git reads run commands, so they stay in order.
READ_ONLY_TOOLS = frozenset({"list_files", "glob", "read_file", "search_code", "find_relevant_code", "fetch_url", "web_search"})
MAX_PARALLEL = 6


def leading_reads(calls: list[dict[str, Any]], allowed_tools: set[str] | None) -> list[int]:
    """Indexes of the read-only calls at the start of a round, stopping at the first call that isn't one.

    A read after a write must see the write, so nothing past the first other call is run early. Fewer than two
    reads gain nothing, so the list is empty then."""
    picked: list[int] = []
    for i, call in enumerate(calls):
        name = str(call.get("name") or "")
        if name not in READ_ONLY_TOOLS or (allowed_tools is not None and name not in allowed_tools):
            break
        if not isinstance(call.get("args") or {}, dict):
            break
        picked.append(i)
    return picked if len(picked) >= 2 else []


async def prefetch(
    calls: list[dict[str, Any]],
    indexes: list[int],
    run: Callable[[str, dict[str, Any]], dict[str, Any]],
    *,
    limit: int = MAX_PARALLEL,
) -> dict[int, dict[str, Any]]:
    """Run the chosen calls in threads, at most `limit` at once. A call that raises is left out, so the loop runs it
    again in order and handles the error exactly as before."""
    if not indexes:
        return {}
    gate = asyncio.Semaphore(max(1, limit))

    async def one(i: int) -> tuple[int, dict[str, Any] | None]:
        call = calls[i]
        async with gate:
            try:
                out = await asyncio.to_thread(run, str(call.get("name") or ""), dict(call.get("args") or {}))
            except Exception:  # noqa: BLE001
                return i, None
        return i, out if isinstance(out, dict) else None

    done = await asyncio.gather(*(one(i) for i in indexes))
    return {i: out for i, out in done if out is not None}
