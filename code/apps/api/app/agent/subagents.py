"""Subagents and long tasks for Saker Code.

- ``run_subagent``: the main agent hands a self-contained question to a helper that reads the project
  (and the web) with read-only tools in its own context, then reports back. Several run at once.
- ``compact``: long tasks keep going without running out of room; older tool results are shortened,
  the goal and the newest steps stay whole.
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from typing import Any, Awaitable, Callable

from app.agent.tools import execute_tool, tool_specs

SUBAGENT_TOOLS = ("list_files", "glob", "read_file", "search_code", "find_relevant_code", "fetch_url", "web_search", "git_status", "git_diff")
SUBAGENT_MAX_STEPS = 12
REPORT_MAX_CHARS = 8000
MAX_PARALLEL = 4

# Long tasks: how many model turns one task may take (the time and usage limits still apply).
MAX_STEPS = max(10, int(os.getenv("SAKER_AGENT_MAX_STEPS", "160")))
COMPACT_AT_CHARS = int(os.getenv("SAKER_AGENT_COMPACT_AT_CHARS", "240000"))
KEEP_RECENT = 8

SPEC: dict[str, Any] = {
    "name": "run_subagent",
    "description": (
        "Hand a self-contained question to a helper agent. It reads the project and the web with read-only tools in "
        "its own context and reports back a short summary with file paths. Use it to explore a large codebase, find "
        "every place something is used, or compare options without filling your own context. You can call several in "
        "one turn; they run at the same time. Helpers can't change files or run commands."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "task": {"type": "string", "description": "What the helper should find out, with everything it needs to know."},
            "name": {"type": "string", "description": "A short label for the helper, like 'Find auth code'."},
        },
        "required": ["task"],
        "additionalProperties": False,
    },
}

SYSTEM = (
    "You are a helper agent for Saker Code. Another agent gave you a question about a software project. "
    "Answer it by reading the project with the read-only tools (and the web if needed). You can't change anything. "
    "Be quick: search before reading whole files. When you know enough, stop calling tools and write a concise report: "
    "what you found, with file paths (and line hints), and anything you couldn't confirm. No preamble."
)

Charge = Callable[[Any], Awaitable[None]]  # records usage for one model answer; raises PermissionError at the limit


def _tool_payload() -> list[dict[str, Any]]:
    specs = [s for s in tool_specs() if s["name"] in SUBAGENT_TOOLS]
    return [{"type": "function", "function": {"name": s["name"], "description": s.get("description") or "",
                                              "parameters": s.get("parameters") or {"type": "object"}}} for s in specs]


async def run_one(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    model_id: str,
    question: str,
    tree_preview: str,
    *,
    complete: Callable[..., Awaitable[Any]],
    charge: Charge,
    parse_calls: Callable[[str], list[dict[str, Any]]],
) -> dict[str, Any]:
    """One helper agent, start to finish. Returns {ok, report, steps, files_read}."""
    question = (question or "").strip()
    if not question:
        return {"ok": False, "reason": "Give the helper a question."}
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Question:\n{question}\n\nProject files:\n{tree_preview}"},
    ]
    files_read: list[str] = []
    payload = _tool_payload()
    for step in range(SUBAGENT_MAX_STEPS):
        last = step == SUBAGENT_MAX_STEPS - 1
        if last:
            messages.append({"role": "user", "content": "Out of steps: write your report now from what you found."})
        result = await complete(model_id, messages, tools=None if last else payload)
        await charge(result)
        calls = list(result.tool_calls or [])[: -1 if getattr(result, "truncated", False) else None] or parse_calls(result.text or "")
        if not calls or last:
            return {"ok": True, "report": (result.text or "").strip()[:REPORT_MAX_CHARS] or "(no findings)",
                    "steps": step + 1, "files_read": files_read[:40]}
        outs = []
        for call in calls[:8]:
            name = str(call.get("name") or "")
            args = call.get("args") if isinstance(call.get("args"), dict) else {}
            if name not in SUBAGENT_TOOLS:
                outs.append({"name": name, "result": {"ok": False, "reason": "Helpers can only read."}})
                continue
            out = await asyncio.to_thread(execute_tool, project_id, name, args, approve_dangerous=False, task_id=task_id)
            if isinstance(out, dict):
                out.pop("_image", None)
            if name == "read_file" and args.get("path"):
                files_read.append(str(args["path"]))
            outs.append({"name": name, "result": out})
        said = (result.text or "").strip()
        called = json.dumps([{"name": c.get("name"), "args": c.get("args") or {}} for c in calls[:8]])[:4000]
        messages.append({"role": "assistant", "content": (said + "\n\n" if said else "") + f"(I called these tools: {called})"})
        messages.append({"role": "user", "content": "Tool results (JSON), in order:\n"
                         + json.dumps(outs, default=str)[:60000]})
    return {"ok": False, "reason": "The helper ran out of steps."}


async def run_many(calls: list[dict[str, Any]], runner: Callable[[str], Awaitable[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Run several helpers at once (at most MAX_PARALLEL at a time), results in the same order."""
    gate = asyncio.Semaphore(MAX_PARALLEL)

    async def one(call: dict[str, Any]) -> dict[str, Any]:
        args = call.get("args") if isinstance(call.get("args"), dict) else {}
        async with gate:
            try:
                return await runner(str(args.get("task") or ""))
            except PermissionError:
                raise
            except Exception as exc:  # noqa: BLE001 - one helper failing never stops the task
                return {"ok": False, "reason": f"The helper stopped: {type(exc).__name__}"}

    return list(await asyncio.gather(*(one(c) for c in calls)))


def _size(messages: list[dict[str, Any]]) -> int:
    return sum(len(str(m.get("content") or "")) for m in messages)


def compact(messages: list[dict[str, Any]]) -> bool:
    """Shorten older steps when the conversation gets long. Keeps the system prompt, the goal and the newest steps
    whole. Returns True when it shortened anything."""
    if _size(messages) <= COMPACT_AT_CHARS or len(messages) <= KEEP_RECENT + 2:
        return False
    changed = False
    for m in messages[2:-KEEP_RECENT]:
        text = str(m.get("content") or "")
        limit = 1200 if m.get("role") == "user" else 2000
        if len(text) > limit and not m.get("_compacted"):
            m["content"] = text[:limit] + "\n… (older step shortened to save room; re-read files if you need details)"
            m["_compacted"] = True
            m.pop("images", None)
            for key in ("_native", "_results", "_results_text"):  # a shortened step goes back as text only
                m.pop(key, None)
            changed = True
    return changed
