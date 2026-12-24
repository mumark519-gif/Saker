"""Tool servers (MCP) for the Saker Code agent when people connect many of them.

Offering every tool of every server makes the prompt long and, past a limit, the first tools in list order crowd the
rest out. Instead the agent sees the tools that matter for this task: ones it loaded or used, the servers the task
names, the best word matches, and at least two from every server so it knows each one is there. The rest load on
demand with ``find_mcp_tools``, like a tool search. (Saker Work's agent does the same in agent_loop.py.)
"""
from __future__ import annotations

import json
import re
from typing import Any

MAX_OFFERED = 40
MAX_LOADED = 40
MAX_FOUND = 8
MAX_RESULT_CHARS = 40_000
FIND = "find_mcp_tools"
_STOP = frozenset("a an and are as at be by can do for from get go has have how i if in into is it its me my of on or "
                  "our please so that the their them then there these this to up us use using want was we what when "
                  "where which who will with you your".split())


def words(text: str) -> set[str]:
    out = set()
    for word in re.findall(r"[a-z0-9]+", str(text or "").lower()):
        if len(word) > 2 and word not in _STOP:
            out.add(word)
            if len(word) > 4 and word.endswith("s"):
                out.add(word[:-1])
    return out


def server_of(spec: dict[str, Any]) -> str:
    return str(spec["name"]).split(":", 2)[1]


def named_servers(text: str, servers: list[str]) -> set[str]:
    low = str(text or "").lower()
    found = set()
    for name in servers:
        spoken = "[ _-]?".join(re.escape(p) for p in re.split(r"[-_ ]+", name.lower()) if p)
        if spoken and re.search(rf"\b{spoken}\b", low):
            found.add(name)
    return found


def score(spec: dict[str, Any], ask: set[str], named: set[str]) -> float:
    tool = str(spec.get("mcp_tool") or "")
    value = 3.0 * len(ask & words(tool.replace("_", " ").replace("-", " "))) + len(ask & words(spec.get("description") or ""))
    if server_of(spec) in named:
        value += 10
    return value


def offered(specs: list[dict[str, Any]], ask: str, keep: set[str]) -> list[dict[str, Any]]:
    """The tools the model sees this step, in their original order (so the list stays stable between steps)."""
    if len(specs) <= MAX_OFFERED:
        return specs
    servers = list(dict.fromkeys(server_of(s) for s in specs))
    named, asked = named_servers(ask, servers), words(ask)
    ranked = sorted(specs, key=lambda s: -(1000 if s["name"] in keep else 0) - score(s, asked, named))
    chosen: list[str] = []
    for server in servers:
        chosen += [s["name"] for s in ranked if server_of(s) == server][:2]
    for spec in ranked:
        if len(chosen) >= MAX_OFFERED:
            break
        if spec["name"] not in chosen:
            chosen.append(spec["name"])
    limit = max(MAX_OFFERED, len(keep & {s["name"] for s in specs}))
    picked = set(chosen[:limit])
    return [s for s in specs if s["name"] in picked]


def find_spec(specs: list[dict[str, Any]], shown: list[dict[str, Any]]) -> dict[str, Any]:
    visible = {s["name"] for s in shown}
    hidden: dict[str, int] = {}
    for spec in specs:
        if spec["name"] not in visible:
            hidden[server_of(spec)] = hidden.get(server_of(spec), 0) + 1
    more = ", ".join(f"{server} ({count} more)" for server, count in hidden.items())
    return {
        "name": FIND,
        "description": ("Your connected tool servers have more tools than are loaded right now. Not loaded yet: " + more
                        + ". Before saying a server can't do something, search here with a few plain words (\"create "
                        "issue\", \"query table\"), optionally naming the server. Matching tools are ready on your next step."),
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "server": {"type": "string", "enum": sorted(hidden) or sorted({server_of(s) for s in specs})}},
            "required": ["query"]},
    }


def find(specs: list[dict[str, Any]], query: str, server: str | None = None) -> list[dict[str, Any]]:
    pool = [s for s in specs if server_of(s) == server] if server else specs
    pool = pool or specs
    asked = words(query)
    named = named_servers(query, list({server_of(s) for s in pool}))
    scored = [(value, s) for s in pool if (value := score(s, asked, named)) >= 1]
    scored.sort(key=lambda pair: -pair[0])
    return [s for _, s in scored[:MAX_FOUND]]


def result_text(result: Any) -> str:
    """An MCP tool result as text the model reads well: the text parts, then structured data if there's no text."""
    if not isinstance(result, dict):
        return result if isinstance(result, str) else json.dumps(result, default=str)
    parts = []
    for block in result.get("content") or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and str(block.get("text") or "").strip():
            parts.append(str(block["text"]).strip())
        elif block.get("type") == "resource" and isinstance(block.get("resource"), dict):
            res = block["resource"]
            parts.append(f"[{res.get('uri') or 'resource'}]\n{str(res.get('text') or '').strip()}".strip())
        elif block.get("type") in {"image", "audio"}:
            parts.append(f"[{block['type']} returned by the server]")
    if not parts and result.get("structuredContent") is not None:
        parts.append(json.dumps(result["structuredContent"], default=str, indent=1))
    if not parts:
        rest = {k: v for k, v in result.items() if k not in {"content", "isError", "_meta"}}
        return json.dumps(rest, default=str) if rest else "The tool ran and returned nothing."
    text = "\n\n".join(parts)
    return text if len(text) <= MAX_RESULT_CHARS else text[:MAX_RESULT_CHARS] + "\n…(cut: ask for less, e.g. a filter or a smaller page)"
