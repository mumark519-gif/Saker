from __future__ import annotations

import uuid
from typing import Any, Callable

from app.services import files as file_service
from app.services.sandbox import ExecResult, run_command


ToolFn = Callable[..., dict[str, Any]]


def tool_specs() -> list[dict[str, Any]]:
    return [
        {
            "name": "list_files",
            "description": "List project file tree",
            "parameters": {},
        },
        {
            "name": "read_file",
            "description": "Read a project file",
            "parameters": {"path": "string"},
        },
        {
            "name": "search_code",
            "description": "Search project files for a query",
            "parameters": {"query": "string"},
        },
        {
            "name": "write_file",
            "description": "Create or overwrite a project file",
            "parameters": {"path": "string", "content": "string"},
        },
        {
            "name": "run_terminal",
            "description": "Run an approved/sandboxed terminal command",
            "parameters": {"command": "string", "approved": "boolean"},
        },
    ]


def execute_tool(
    project_id: uuid.UUID,
    name: str,
    args: dict[str, Any],
    *,
    approve_dangerous: bool = False,
) -> dict[str, Any]:
    if name == "list_files":
        return {"ok": True, "entries": file_service.list_tree(project_id)}
    if name == "read_file":
        content = file_service.read_file(project_id, str(args.get("path", "")))
        return {"ok": True, "path": args.get("path"), "content": content}
    if name == "search_code":
        hits = file_service.search_files(project_id, str(args.get("query", "")))
        return {"ok": True, "hits": hits}
    if name == "write_file":
        path = str(args.get("path", ""))
        content = str(args.get("content", ""))
        file_service.write_file(project_id, path, content)
        return {"ok": True, "path": path, "bytes": len(content.encode("utf-8")), "modified": True}
    if name == "run_terminal":
        command = str(args.get("command", ""))
        approved = bool(args.get("approved")) or approve_dangerous
        result: ExecResult = run_command(project_id, command, approved=approved)
        return {
            "ok": result.ok,
            "blocked": result.blocked,
            "reason": result.reason,
            "exit_code": result.exit_code,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "executed": not result.blocked,
        }
    return {"ok": False, "error": f"Unknown tool: {name}"}
