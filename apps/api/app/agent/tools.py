from __future__ import annotations

import fnmatch
import uuid
from typing import Any

from fastapi import HTTPException

from app.services import files as file_service
from app.services.checkpoints import save_file_checkpoint
from app.services.diffing import apply_replacement, unified_diff
from app.services.sandbox import ExecResult, run_command


def tool_specs() -> list[dict[str, Any]]:
    return [
        {"name": "list_files", "description": "List project file tree", "parameters": {}},
        {"name": "glob", "description": "Find files by glob pattern (e.g. **/*.py)", "parameters": {"pattern": "string"}},
        {"name": "read_file", "description": "Read a project file", "parameters": {"path": "string"}},
        {"name": "search_code", "description": "Search project files for a query", "parameters": {"query": "string"}},
        {
            "name": "edit_file",
            "description": "Exact string replacement edit (preferred for surgical changes)",
            "parameters": {"path": "string", "old_string": "string", "new_string": "string", "replace_all": "boolean"},
        },
        {
            "name": "write_file",
            "description": "Create or overwrite a whole file",
            "parameters": {"path": "string", "content": "string"},
        },
        {"name": "delete_file", "description": "Delete a file", "parameters": {"path": "string"}},
        {
            "name": "run_terminal",
            "description": "Run an approved/sandboxed terminal command",
            "parameters": {"command": "string", "approved": "boolean"},
        },
    ]


def _snapshot_before(project_id: uuid.UUID, task_id: uuid.UUID | None, path: str) -> str | None:
    try:
        before = file_service.read_file(project_id, path)
    except HTTPException:
        before = None
    if task_id is not None:
        save_file_checkpoint(project_id, task_id, path, before)
    return before


def execute_tool(
    project_id: uuid.UUID,
    name: str,
    args: dict[str, Any],
    *,
    approve_dangerous: bool = False,
    task_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    if name == "list_files":
        return {"ok": True, "entries": file_service.list_tree(project_id)}

    if name == "glob":
        pattern = str(args.get("pattern") or "**/*")
        entries = file_service.list_tree(project_id)
        matches = [e["path"] for e in entries if e["type"] == "file" and fnmatch.fnmatch(e["path"], pattern)]
        return {"ok": True, "pattern": pattern, "matches": matches[:200]}

    if name == "read_file":
        content = file_service.read_file(project_id, str(args.get("path", "")))
        return {"ok": True, "path": args.get("path"), "content": content}

    if name == "search_code":
        hits = file_service.search_files(project_id, str(args.get("query", "")))
        return {"ok": True, "hits": hits}

    if name == "write_file":
        path = str(args.get("path", ""))
        content = str(args.get("content", ""))
        before = _snapshot_before(project_id, task_id, path)
        file_service.write_file(project_id, path, content)
        diff = unified_diff(path, before or "", content)
        return {
            "ok": True,
            "path": path,
            "bytes": len(content.encode("utf-8")),
            "modified": True,
            "created": before is None,
            "diff": diff,
        }

    if name == "edit_file":
        path = str(args.get("path", ""))
        old = str(args.get("old_string", ""))
        new = str(args.get("new_string", ""))
        replace_all = bool(args.get("replace_all"))
        before = file_service.read_file(project_id, path)
        if task_id is not None:
            save_file_checkpoint(project_id, task_id, path, before)
        try:
            after, n = apply_replacement(before, old, new, replace_all=replace_all)
        except ValueError as exc:
            return {"ok": False, "path": path, "error": str(exc)}
        file_service.write_file(project_id, path, after)
        return {
            "ok": True,
            "path": path,
            "modified": True,
            "replacements": n,
            "diff": unified_diff(path, before, after),
        }

    if name == "delete_file":
        path = str(args.get("path", ""))
        before = _snapshot_before(project_id, task_id, path)
        file_service.delete_path(project_id, path)
        return {
            "ok": True,
            "path": path,
            "deleted": True,
            "diff": unified_diff(path, before or "", ""),
        }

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
