from __future__ import annotations

import fnmatch
import uuid
from typing import Any

from fastapi import HTTPException

from app.services import files as file_service
from app.services.checkpoints import save_file_checkpoint
from app.services.diffing import apply_replacement, unified_diff
from app.services.sandbox import ExecResult, run_command


def _search_ready() -> bool:
    from app.config import get_settings

    return bool(get_settings().tavily_api_key)


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


_STR = {"type": "string"}
_BOOL = {"type": "boolean"}


def tool_specs(*, on_computer: bool = False) -> list[dict[str, Any]]:
    """Built-in agent tools. Parameters are real JSON Schema (draft 2020-12), which every provider requires.

    ``on_computer``: the project is a folder on the person's own computer, which runs background jobs itself.
    """
    return [
        {"name": "list_files", "description": "List project file tree", "parameters": _obj({})},
        {
            "name": "glob",
            "description": "Find files by glob pattern (e.g. **/*.py)",
            "parameters": _obj({"pattern": {**_STR, "description": "Glob pattern, e.g. **/*.py"}}, ["pattern"]),
        },
        {"name": "read_file", "description": "Read a project file", "parameters": _obj({"path": _STR}, ["path"])},
        {
            "name": "search_code",
            "description": "Search project files for exact text (a name, a string, an error message)",
            "parameters": _obj({"query": _STR}, ["query"]),
        },
        {
            "name": "find_relevant_code",
            "description": (
                "Find the code that's about something, by meaning, across the whole project (like Cursor's @codebase): "
                "describe it in words, e.g. 'where payments are confirmed' or 'login rate limiting'. Returns the most "
                "relevant pieces with file paths and line ranges. Use it first in a codebase you don't know yet, then "
                "read_file the best hits; use search_code when you know the exact text."),
            "parameters": _obj({"query": _STR}, ["query"]),
        },
        {
            "name": "edit_file",
            "description": "Exact string replacement edit (preferred for surgical changes)",
            "parameters": _obj(
                {"path": _STR, "old_string": _STR, "new_string": _STR, "replace_all": _BOOL},
                ["path", "old_string", "new_string"],
            ),
        },
        {
            "name": "write_file",
            "description": "Create or overwrite a whole file",
            "parameters": _obj({"path": _STR, "content": _STR}, ["path", "content"]),
        },
        {"name": "delete_file", "description": "Delete a file", "parameters": _obj({"path": _STR}, ["path"])},
        {
            "name": "run_terminal",
            "description": (
                "Run an approved/sandboxed terminal command. Very long output keeps its end and says how much was "
                "cut. A command that runs past the time limit is stopped and returns what it printed so far "
                "(timed_out=true). For a dev server, watcher or anything that keeps running, set background=true: "
                "it keeps going, and Saker waits a few seconds to tell you whether it's serving (with its port and a "
                "preview link), already stopped (with its exit code and output), or still starting. Then use "
                "check_job and stop_job."
            ),
            "parameters": _obj(
                {
                    "command": _STR,
                    "approved": _BOOL,
                    "background": {**_BOOL, "description": "Keep it running and write its output to a log"},
                },
                ["command"],
            ),
        },
        {
            "name": "fetch_url",
            "description": "Open a public web page and read its text (docs, API references, error messages, release notes)",
            "parameters": _obj({"url": {**_STR, "description": "Full http(s) address"}}, ["url"]),
        },
        *([{
            "name": "look_at_page",
            "description": ("Open a page in a real browser and look at it: the app you're building (give the port it runs on in "
                            "the project's cloud computer; start it in the background first) or any public address. You get a "
                            "screenshot, the page text, console errors and failed requests. Use it to check your UI work "
                            "on desktop and phone sizes, and to see a bug the person describes."),
            "parameters": _obj({
                "port": {"type": "integer", "description": "The port your app listens on, e.g. 5173 or 3000"},
                "path": {**_STR, "description": "Page path with port, e.g. /settings"},
                "url": {**_STR, "description": "Or a full public address"},
                "mobile": {**_BOOL, "description": "Phone size (390 wide) instead of desktop"},
                "full_page": {**_BOOL, "description": "Capture the whole page, not just the first screen"},
                "wait_for": {**_STR, "description": "Text to wait for before looking (up to 15 s), for pages that "
                                                    "load their data after the page opens, e.g. a heading or a total"},
            }),
        }] if _browser_ready() else []),
        *([{
            "name": "check_job",
            "description": ("See how a background job (started with run_terminal background=true) is doing: running, "
                            "serving on a port, or stopped with its exit code, plus its newest output. Pass since= the "
                            "next_since from your last check to get only new output. Without job_id, lists the jobs."),
            "parameters": _obj({
                "job_id": {**_STR, "description": "The job id, e.g. 3f9a1c2b"},
                "since": {"type": "integer", "description": "Only output after this many bytes of the log"},
            }),
        }, {
            "name": "stop_job",
            "description": "Stop a background job and everything it started, e.g. to restart a dev server after a config change",
            "parameters": _obj({"job_id": {**_STR, "description": "The job id, e.g. 3f9a1c2b"}}, ["job_id"]),
        }] if on_computer or _jobs_ready() else []),
        *([{
            "name": "web_search",
            "description": "Search the web for docs, error messages, library versions or anything current; then open a result with fetch_url",
            "parameters": _obj({"query": {**_STR, "description": "What to search for"}}, ["query"]),
        }] if _search_ready() else []),
        {
            "name": "git_status",
            "description": "Show the git branch and which files changed (read-only)",
            "parameters": _obj({}),
        },
        {
            "name": "git_diff",
            "description": "Show the uncommitted changes as a diff, optionally for one file (read-only)",
            "parameters": _obj({"path": {**_STR, "description": "Optional file path"}}),
        },
        {
            "name": "create_pull_request",
            "description": "When the work is done and tests pass: commit all changes to a branch, push it to GitHub and open a pull request. Returns its link.",
            "parameters": _obj(
                {
                    "title": {**_STR, "description": "Short, imperative title, e.g. 'Fix session expiry'"},
                    "body": {**_STR, "description": "What changed and why, and how it was tested (Markdown)"},
                    "branch": {**_STR, "description": "Optional branch name, e.g. saker/fix-session"},
                },
                ["title", "body"],
            ),
        },
        {
            "name": "update_todos",
            "description": "Replace the task checklist (Claude Code–style todos) for progress tracking",
            "parameters": _obj(
                {
                    "todos": {
                        "type": "array",
                        "items": _obj(
                            {
                                "id": _STR,
                                "content": _STR,
                                "status": {
                                    "type": "string",
                                    "enum": ["pending", "in_progress", "completed", "cancelled"],
                                },
                            },
                            ["content", "status"],
                        ),
                    }
                },
                ["todos"],
            ),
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


def _internal_path(path: str) -> bool:
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    return bool(parts) and parts[0] == ".saker"


def _jobs_ready() -> bool:
    from app.services import cloud_box

    return cloud_box.enabled()


def _browser_ready() -> bool:
    from app.services import cloud_box, page_look

    return cloud_box.enabled() or page_look.available()


def execute_tool(
    project_id: uuid.UUID,
    name: str,
    args: dict[str, Any],
    *,
    approve_dangerous: bool = False,
    task_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Run one tool. A refusal from the file service (missing file, bad path, too big) comes back as a failed result the
    agent can read and act on, instead of ending the whole task as an internal error."""
    try:
        return _execute_tool(project_id, name, args, approve_dangerous=approve_dangerous, task_id=task_id)
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        out: dict[str, Any] = {"ok": False, "error": detail}
        if isinstance(args, dict) and args.get("path"):
            out["path"] = args.get("path")
        if exc.status_code == 404 and name in {"read_file", "edit_file", "delete_file"}:
            out["hint"] = "No file at that path. Use list_files or glob to find the right one, or write_file to create it."
        return out


def _execute_tool(
    project_id: uuid.UUID,
    name: str,
    args: dict[str, Any],
    *,
    approve_dangerous: bool = False,
    task_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    if name in {"read_file", "write_file", "edit_file"} and _internal_path(str(args.get("path", ""))):
        return {"ok": False, "error": "That's Saker's own undo data, not part of the project. Work with the project's files."}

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

    if name == "find_relevant_code":
        from app.services import code_index

        found = code_index.search(project_id, str(args.get("query", "")))
        return {"ok": True, "results": found} if found else {"ok": True, "results": [], "note": "Nothing matched. Try other words or search_code."}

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
            "before": before or "",
            "after": content,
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
            "before": before,
            "after": after,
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
            "before": before or "",
            "after": "",
            "diff": unified_diff(path, before or "", ""),
        }

    if name == "run_terminal":
        command = str(args.get("command", ""))
        approved = bool(args.get("approved")) or approve_dangerous
        background = bool(args.get("background"))
        result: ExecResult = run_command(project_id, command, approved=approved, background=background)
        out = {
            "ok": result.ok,
            "blocked": result.blocked,
            "reason": result.reason,
            "exit_code": result.exit_code,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "executed": not result.blocked,
            "timed_out": result.timed_out,
            "truncated": result.truncated,
        }
        if result.job:
            out["job"] = {k: result.job[k] for k in ("job_id", "log", "status", "running", "exit_code", "port", "url")
                          if result.job.get(k) is not None}
        return out

    if name in {"check_job", "stop_job"}:
        from app.services import bridge, cloud_box, local_jobs

        job_id = str(args.get("job_id") or "").strip()
        since = args.get("since")
        since_n = int(since) if isinstance(since, (int, float)) and since >= 0 else None
        if bridge.is_local(project_id):
            if name == "stop_job":
                return local_jobs.stop(project_id, job_id)
            return local_jobs.check(project_id, job_id or None, since=since_n)
        if not cloud_box.enabled():
            return {"ok": False, "error": "Background jobs run on Saker's cloud computer or your own computer, and this "
                                          "project uses neither."}
        try:
            if name == "stop_job":
                return cloud_box.stop_job(project_id, job_id)
            return cloud_box.check_job(project_id, job_id or None, since=since_n)
        except cloud_box.CloudBoxError as exc:
            return {"ok": False, "error": str(exc)}

    if name in {"git_status", "git_diff"}:
        return _git_read(project_id, name, args)

    if name == "create_pull_request":
        from app.db import SessionLocal
        from app.models import Project
        from app.services.github_pr import open_pull_request

        with SessionLocal() as db:
            project = db.get(Project, project_id)
            if project is None:
                return {"ok": False, "error": "Project not found"}
            try:
                pr = open_pull_request(db, project, title=str(args.get("title") or ""), body=str(args.get("body") or ""),
                                       branch=(str(args.get("branch")) if args.get("branch") else None))
            except HTTPException as exc:
                return {"ok": False, "error": str(exc.detail)}
        return {"ok": True, **pr}

    if name == "web_search":
        from app.services import webfetch

        try:
            return {"ok": True, **webfetch.search(str(args.get("query", "")))}
        except webfetch.FetchError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception:  # noqa: BLE001
            return {"ok": False, "error": "Web search didn't work this time."}

    if name == "look_at_page":
        from app.services import bridge, cloud_box

        if bridge.is_local(project_id):
            return {"ok": False, "error": "This project is a folder on the person's computer, so Saker can't open its app here. "
                                          "Check a public address instead, or ask the person to describe or screenshot it."}
        port = args.get("port")
        if port and not cloud_box.enabled():
            return {"ok": False, "error": "This project has no cloud computer to run the app on. Look at a public address instead."}
        try:
            return cloud_box.look_at_page(project_id, url=args.get("url") if not port else None,
                                          port=int(port) if port else None, path=str(args.get("path") or "/"),
                                          mobile=bool(args.get("mobile")), full_page=bool(args.get("full_page")),
                                          wait_for=str(args.get("wait_for") or "") or None)
        except (cloud_box.CloudBoxError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

    if name == "fetch_url":
        from app.services import webfetch

        try:
            return {"ok": True, **webfetch.fetch(str(args.get("url", "")))}
        except webfetch.FetchError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception:  # noqa: BLE001
            return {"ok": False, "error": "Couldn't open that page."}

    if name == "update_todos":
        raw = args.get("todos") or []
        if not isinstance(raw, list):
            return {"ok": False, "error": "todos must be an array"}
        cleaned: list[dict[str, Any]] = []
        allowed = {"pending", "in_progress", "completed", "cancelled"}
        for i, item in enumerate(raw[:40]):
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "pending").lower()
            if status not in allowed:
                status = "pending"
            cleaned.append(
                {
                    "id": str(item.get("id") or f"t{i + 1}"),
                    "content": str(item.get("content") or "")[:500],
                    "status": status,
                }
            )
        return {"ok": True, "todos": cleaned}

    return {"ok": False, "error": f"Unknown tool: {name}"}


def _git_read(project_id: uuid.UUID, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Read-only git, on Saker or on the person's computer."""
    import shlex

    from app.services import bridge, gitops

    path = str(args.get("path") or "").strip()
    if bridge.is_local(project_id):
        cmd = "git status --short --branch" if name == "git_status" else "git diff" + (f" -- {shlex.quote(path)}" if path else "")
        try:
            out = bridge.call(project_id, "exec", {"command": cmd, "timeout": 60}) or {}
        except HTTPException as exc:
            return {"ok": False, "error": str(exc.detail)}
        return {"ok": int(out.get("exit_code", -1)) == 0, "output": str(out.get("stdout", ""))[:60_000], "error": str(out.get("stderr", ""))[:2000]}
    if not gitops.is_repo(project_id):
        # Not an error: plenty of projects start without git. Changes are still tracked for undo.
        return {"ok": True, "git": False, "note": "This project doesn't use git yet, so there's no git status or diff. "
                "Use the files you changed this run (and the earlier runs listed in the chat) instead."}
    if name == "git_status":
        return {"ok": True, **gitops.status(project_id)}
    return {"ok": True, **gitops.diff(project_id, path=path or None)}
