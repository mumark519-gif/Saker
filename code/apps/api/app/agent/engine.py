from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.agent import loop_guard, parallel_reads, subagents
from app.agent.proof import MAX_REPAIR_CYCLES, repair_prompt, verify_completion
from app.agent.tools import execute_tool, tool_specs
from app.ai.adapters import ProviderError, complete_with_fallback, stream_complete
from app.models import (
    AgentEvent,
    AgentTask,
    AgentTaskStatus,
    Conversation,
    Message,
    PlanTier,
    Project,
    UsageEvent,
    User,
)
from app.services import files as file_service
from app.services.artifacts import write_task_summary
from app.services.credits import debit_usage, require_usage
from app.services.entitlements import limits_for
from app.services.hooks import run_hook_phase
from app.services.provider_keys import bind_for_user
from app.services.queue import execution_timed_out, release_lease
from app.services.rules import load_project_rules
from app.services.skills import (
    list_project_skills,
    mode_hint_from_slash,
    resolve_skills_for_prompt,
)

logger = logging.getLogger(__name__)

TOOL_CALL_RE = re.compile(r"```tool\s*(\{.*?\})\s*```", re.S)
PLAN_BLOCK_RE = re.compile(r"```plan\s*(\{.*?\})\s*```", re.S)

READ_ONLY_TOOLS: tuple[str, ...] = ("list_files", "glob", "read_file", "search_code", "find_relevant_code", "fetch_url", "web_search", "look_at_page", "git_status", "git_diff", "update_todos", "check_job")
WRITE_TOOLS: frozenset[str] = frozenset({"write_file", "edit_file", "delete_file", "run_terminal", "stop_job"})


def _connections_note(db: Session, user_id: Any, project_row: Any) -> str:
    """What's connected to the person's Saker account, so "is GitHub connected?" gets a true answer from Saker's
    own records, not from guessing with git commands in the project folder."""
    from app.models import GitHubConnection

    gh = db.query(GitHubConnection).filter(GitHubConnection.user_id == user_id).first()
    lines = [
        "\n\nThe person's Saker account (facts, use them to answer questions about their setup):",
        f"- GitHub: connected as @{gh.github_login}. Saker can clone their repos, push branches and open pull requests."
        if gh else "- GitHub: not connected. They can connect it in Saker Code → Settings → GitHub (or the repo picker "
                   "under the message box). Until then, Saker can't clone private repos or open pull requests for them.",
    ]
    if project_row is not None:
        if getattr(project_row, "github_repo", None):
            lines.append(f"- This project is the GitHub repo {project_row.github_repo}.")
        elif getattr(project_row, "local_path", None):
            lines.append("- This project is a folder on their own computer (through Saker Connect).")
        else:
            lines.append("- This project is a workspace on Saker's cloud computer, not linked to a GitHub repo.")
    lines.append("When asked whether something is connected, answer from these facts first; only check the folder with "
                 "git commands if they ask about the folder itself.")
    return "\n".join(lines)


def _allowed_tools_for_mode(mode: str) -> set[str] | None:
    """Return allowed tool names, or None if all tools are allowed."""
    m = (mode or "agent").lower()
    if m in {"ask", "review"}:
        return set(READ_ONLY_TOOLS) | {"remember", "forget"}  # memory is not a change to the project
    if m == "plan":  # helpers only read, so planning can use them
        return set(READ_ONLY_TOOLS) | {"remember", "forget", "run_subagent"}
    return None


def _filtered_tool_specs(mode: str, *, on_computer: bool = False) -> list[dict[str, Any]]:
    allowed = _allowed_tools_for_mode(mode)
    specs = tool_specs(on_computer=on_computer)
    if (mode or "agent").lower() in {"agent", "debug", "plan"}:
        specs = specs + [subagents.SPEC]
    if allowed is None:
        return specs
    return [s for s in specs if s["name"] in allowed]


MCP_RESULT_MAX_CHARS = 40_000


def _mcp_allowed_for(db: Session, user_id: uuid.UUID) -> bool:
    from app.models import User
    from app.services.mcp_policy import plan_allows_mcp

    user = db.get(User, user_id)
    return bool(user and plan_allows_mcp(user))


def _mcp_tool_specs(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    from app.models import McpServer
    from app.services.mcp_policy import SERVER_NAME_RE, is_read_only

    if not _mcp_allowed_for(db, user_id):
        return []
    rows = (
        db.query(McpServer)
        .filter(McpServer.user_id == user_id, McpServer.enabled.is_(True), McpServer.status == "connected")
        .all()
    )
    specs: list[dict[str, Any]] = []
    for row in rows:
        if not SERVER_NAME_RE.match(row.name or ""):
            continue  # names with spaces or ":" can't be sent to model providers; rename to use
        for tool in row.tools or []:
            if not isinstance(tool, dict):
                continue
            name = str(tool.get("name") or "").strip()
            if not name:
                continue
            specs.append(
                {
                    "name": f"mcp:{row.name}:{name}",
                    "description": f"[MCP:{row.name}] {tool.get('description') or name}",
                    "parameters": tool.get("inputSchema") or {"type": "object"},
                    "mcp_server_id": str(row.id),
                    "mcp_tool": name,
                    "mcp_read_only": is_read_only(tool),
                }
            )
    return specs[:400]  # every connected tool can run; agent.app_tools picks which the model sees each step


def _execute_mcp_tool(db: Session, user_id: uuid.UUID, name: str, args: dict[str, Any]) -> dict[str, Any]:
    import json

    from app.models import McpServer
    from app.services import mcp_access

    # Expected: mcp:<serverName>:<toolName>
    parts = name.split(":", 2)
    if len(parts) != 3:
        return {"ok": False, "error": "Invalid MCP tool name"}
    _, server_name, tool_name = parts
    if not _mcp_allowed_for(db, user_id):
        return {"ok": False, "error": "Tool servers aren't included in this plan."}
    row = (
        db.query(McpServer)
        .filter(McpServer.user_id == user_id, McpServer.name == server_name, McpServer.enabled.is_(True))
        .first()
    )
    if not row:
        return {"ok": False, "error": f"MCP server not found: {server_name}"}
    out = mcp_access.call_tool(db, row, tool_name, args)
    if out.get("auth_required"):
        out["error"] = f"The {server_name} tool server needs the user to sign in again in Skills and tools → Tools."
        return out
    from app.agent import app_tools

    result = out.get("result")
    if out.get("ok") and isinstance(result, dict) and result.get("isError"):
        # The server's own words ("teamId is required"), so the agent can fix the call and try again.
        return {"ok": False, "error": f"{server_name} said: {app_tools.result_text(result)[:1500]}"}
    if out.get("ok"):
        text = app_tools.result_text(result)
        out = {"ok": True, "result": text}
        if len(text) > MCP_RESULT_MAX_CHARS:
            out.update(truncated=True, note=f"Result cut to {MCP_RESULT_MAX_CHARS} characters.")
    return out


def _mode_tool_note(mode: str) -> str:
    allowed = _allowed_tools_for_mode(mode)
    if allowed is None:
        return f"Mode '{mode}': all listed tools are allowed."
    return (
        f"Mode '{mode}': read-only tools only ({', '.join(READ_ONLY_TOOLS)}). "
        "write_file, edit_file, delete_file, and run_terminal are blocked."
    )

HeartbeatFn = Callable[[], bool]


async def _charge_helper(db: Session, task: AgentTask, result: Any, mode: str) -> None:
    """Count a helper agent's answer like the main agent's: same task totals, usage and limits."""
    task.tokens_in += result.tokens_in
    task.tokens_out += result.tokens_out
    task.cost_micros += (result.tokens_in + result.tokens_out) * 2
    meta = {"task_id": str(task.id), "surface": task.surface.value, "mode": mode, "subagent": True}
    db.add(UsageEvent(user_id=task.user_id, kind="agent", model_id=result.model_id, tokens_in=result.tokens_in,
                      tokens_out=result.tokens_out, cost_micros=(result.tokens_in + result.tokens_out) * 2, meta=meta))
    owner = db.get(User, task.user_id)
    if owner:
        debit_usage(db, owner, model_id=result.model_id, tokens_in=result.tokens_in, tokens_out=result.tokens_out,
                    idempotency_key=f"helper:{task.id}:{uuid.uuid4().hex}", meta=meta)
        db.commit()
        require_usage(db, owner)  # the model was checked against the plan when the task started
    else:
        db.commit()


def _preview(image: dict) -> dict:
    """A small copy of a screenshot for the task view."""
    import base64
    import io

    try:
        from PIL import Image

        img = Image.open(io.BytesIO(base64.b64decode(image["data"])))
        img.thumbnail((720, 720))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=62)
        return {"media_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}
    except Exception:  # noqa: BLE001 - no Pillow: skip the preview, the model still sees the full image
        return {}


def _feedback_items(feedback: list[dict]) -> list[str]:
    """Each tool result as JSON text: every result kept, long ones trimmed so one big file can't crowd out the rest."""
    budget = 14000
    per = max(1500, budget // max(1, len(feedback)))
    parts = []
    for item in feedback:
        text = json.dumps(item, default=str)
        parts.append(text if len(text) <= per else text[: per - 40] + ' …(trimmed)"}')
    return parts


def _results_turn(said: str, calls: list[dict], feedback: list[dict], native: dict | None,
                  note: str = "") -> tuple[dict[str, Any], dict[str, Any]]:
    """The model's turn and the tool-results turn for the history. Every model reads the text form. Claude also gets
    its own turn back as it sent it (with its thinking) and each result paired with its call by id, when every call
    it made was run and answered, in order."""
    called = json.dumps([{"name": c.get("name"), "args": c.get("args") or {}} for c in calls])[:6000]
    # A turn that is only tool calls has no text, and providers reject empty messages, so it's always written out.
    turn: dict[str, Any] = {"role": "assistant", "content": (said + "\n\n" if said else "") + f"(I called these tools: {called})"}
    items = _feedback_items(feedback)
    results_text = ("Tool results (JSON), in the same order. Continue, or finish with a summary for the person.\n"
                    + "[" + ",".join(items) + "]")
    results: dict[str, Any] = {"role": "user", "content": results_text + (f"\n\n{note}" if note else "")}
    ids = [str(c.get("id") or "") for c in calls]
    if native and len(feedback) == len(calls) and all(ids) and len(set(ids)) == len(ids):
        turn["_native"] = native
        results["_results"] = [{"id": i, "text": t} for i, t in zip(ids, items)]
        results["_results_text"] = results_text
    return turn, results


def _apply_steering(db: Session, task: AgentTask, messages: list[dict[str, str]]) -> None:
    """Messages the person sent while the agent was working: read before the next step, like Claude Code."""
    pending = (
        db.query(AgentEvent)
        .filter(AgentEvent.task_id == task.id, AgentEvent.kind == "steer")
        .order_by(AgentEvent.created_at)
        .all()
    )
    new = [e for e in pending if not (e.payload or {}).get("consumed")]
    if not new:
        return
    texts = []
    for e in new:
        texts.append(str((e.payload or {}).get("text") or "").strip())
        e.payload = {**(e.payload or {}), "consumed": True}
    db.commit()
    note = "The person sent this while you were working. Take it into account from now on:\n" + "\n".join(f"- {t}" for t in texts if t)
    if messages and messages[-1]["role"] == "user":
        messages[-1] = {**messages[-1], "content": messages[-1]["content"] + "\n\n" + note}
    else:
        messages.append({"role": "user", "content": note})
    _emit(db, task, "steer_applied", {"count": len(texts)})


def _emit(db: Session, task: AgentTask, kind: str, payload: dict[str, Any]) -> None:
    db.add(AgentEvent(task_id=task.id, kind=kind, payload=payload))
    db.commit()


def _parse_tool_calls(text: str) -> list[dict[str, Any]]:
    calls = []
    for match in TOOL_CALL_RE.finditer(text):
        try:
            calls.append(json.loads(match.group(1)))
        except json.JSONDecodeError:
            continue
    return calls


def _finish(db: Session, task: AgentTask) -> None:
    task.finished_at = datetime.now(timezone.utc)
    release_lease(db, task)
    from app.services import phone_notify

    if task.status == AgentTaskStatus.completed:
        phone_notify.send(db, task, "code_done")
    elif task.status == AgentTaskStatus.failed:
        phone_notify.send(db, task, "code_failed", detail=str(task.error or ""))


class _LeaseKeeper:
    """Renews the task's lease every 15 seconds from a background thread until stopped. It also stops by itself once
    the lease is gone (the task finished, was paused or cancelled, or another worker owns it)."""

    def __init__(self, heartbeat: "HeartbeatFn | None", task_id: Any) -> None:
        self._stop = threading.Event()
        if heartbeat:
            def beat() -> None:
                while not self._stop.wait(15):
                    if not heartbeat():
                        return

            threading.Thread(target=beat, daemon=True, name=f"saker-lease-{task_id}").start()

    def stop(self) -> None:
        self._stop.set()


async def run_agent_task(
    db: Session,
    task_id: uuid.UUID,
    *,
    approve_dangerous: bool = False,
    heartbeat: HeartbeatFn | None = None,
) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if not task:
        raise ValueError("task not found")
    if task.cancel_requested:
        task.status = AgentTaskStatus.cancelled
        _finish(db, task)
        _emit(db, task, "status", {"status": "cancelled"})
        return task
    if task.pause_requested:
        task.status = AgentTaskStatus.paused
        _finish(db, task)
        _emit(db, task, "paused", {})
        return task

    user = db.get(User, task.user_id)
    from app.ai.adapters import set_effort

    set_effort(str((task.context or {}).get("effort") or "medium"), agent=True)
    exec_limit = limits_for(user)["max_execution_seconds"] if user else 600
    bind_for_user(db, task.user_id)

    task.status = AgentTaskStatus.planning
    if not task.started_at:
        task.started_at = datetime.now(timezone.utc)
    db.commit()
    _emit(db, task, "status", {"status": "planning", "surface": task.surface.value, "cloud": bool(task.cloud)})

    tree = file_service.list_tree(task.project_id)
    tree_preview = "\n".join(e["path"] for e in tree[:120])
    ide_context = dict(task.context or {})
    # Resume / permission flags from task context (worker also passes approve_dangerous kwarg)
    if ide_context.get("approve_dangerous") or ide_context.get("permission_mode") in {"yolo", "bypass"}:
        approve_dangerous = True
    approved_command = str(ide_context.get("approved_command") or "").strip()
    approved_app = ide_context.get("approved_app") if isinstance(ide_context.get("approved_app"), dict) else None
    permission_mode = str(ide_context.get("permission_mode") or ("yolo" if approve_dangerous else "default"))
    selection = ide_context.get("selection")
    open_files = ide_context.get("open_files") or []
    mentions = ide_context.get("mentions") or []
    mode = ide_context.get("mode") or "agent"
    # Saker Free answers like Claude Free: it reads and explains your project but doesn't change it or run things.
    answers_only = bool(user and user.plan == PlanTier.free)
    if answers_only and mode.lower() not in {"ask", "plan", "review"}:
        mode = "ask"
    slash_mode = mode_hint_from_slash(task.goal or "")
    if slash_mode and (not mode or mode == "agent"):
        mode = slash_mode
    rules = load_project_rules(task.project_id)
    skills = list_project_skills(task.project_id)
    skill_lines = "\n".join(
        f"- {s.get('invoke') or s.get('name')}: {s.get('description')}" for s in skills[:12]
    )
    attachments = ide_context.get("attachments") or []
    explicit_skills = ide_context.get("skills") or ide_context.get("skill_invokes") or []
    skill_bodies = resolve_skills_for_prompt(task.project_id, task.goal or "", list(explicit_skills))

    # Hydrate @mentions with file bodies (Claude Code / Cursor style context)
    mention_bits: list[str] = []
    for path in list(mentions)[:8]:
        try:
            mention_bits.append(f"@{path}:\n{file_service.read_file(task.project_id, str(path))[:4000]}")
        except Exception:  # noqa: BLE001
            mention_bits.append(f"@{path}: (unreadable)")

    mode_note = _mode_tool_note(mode)
    if answers_only:
        mode_note += (
            "\nThe person is on Saker Free: you answer, explain and write code out in full in your reply, but you can't "
            "edit files, run commands or open pull requests on this plan. If they ask you to build or change something, "
            "give them the complete code and exact steps, then add one short line that Saker can make the changes and run "
            "them for them on Pro. Never claim you changed a file."
        )
    project_row = db.get(Project, task.project_id)
    builtin_specs = _filtered_tool_specs(mode, on_computer=bool(project_row is not None and project_row.local_path))
    mcp_specs = _mcp_tool_specs(db, task.user_id) if (mode or "").lower() not in {"ask", "review", "plan"} else []
    from app.services import shared_memory
    owner_email = (db.get(User, task.user_id).email if db.get(User, task.user_id) else None)
    memory_specs = shared_memory.tool_specs(owner_email)
    from app.agent import app_tools

    def _with_mcp() -> list[dict[str, Any]]:
        """Built-in tools, then the tool-server tools that matter for this task (the rest via find_mcp_tools)."""
        keep = set((task.context or {}).get("mcp_loaded") or [])
        shown = app_tools.offered(mcp_specs, task.goal or "", keep)
        extra = [app_tools.find_spec(mcp_specs, shown)] if len(shown) < len(mcp_specs) else []
        return builtin_specs + memory_specs + [{k: v for k, v in s.items() if k not in {"mcp_server_id", "mcp_read_only"}}
                                               for s in shown] + extra

    all_specs = _with_mcp()
    system = (
        "You are Saker Code, the coding agent made by the company Saker. You are warm, direct and expert.\n"
        "If the message is a greeting, small talk or a question that needs no code, just reply naturally in a sentence "
        "or two: no tools, no checklist, no summary of changed files.\n"
        "Prefer edit_file for surgical changes; use write_file for new files.\n"
        "To explain architecture or a flow, draw it with a ```mermaid block; for numbers, a ```chart block with JSON "
        "{\"type\": \"bar\"|\"line\"|\"pie\", \"title\", \"labels\": [...], \"series\": [{\"name\", \"values\": [...]}]}.\n"
        "Use glob/search_code before large edits. Use run_terminal for tests; start dev servers and watchers with "
        "background=true (listening on 0.0.0.0). Read what it tells you: if it stopped, fix the error before anything "
        "else; if it's serving, use the port it names. Check on it with check_job and stop it with stop_job (also "
        "before starting it again, so two copies don't fight over the port).\n"
        f"{mode_note}\n"
        f"Permission mode: {permission_mode}.\n"
        "Use the tools you're given to read, search, edit and run things. You can call several in one turn when they "
        "don't depend on each other. Don't write tool calls as text.\n"
        "Never claim a file was modified, tests passed, or commands ran unless a tool result confirms success.\n"
        "You can read every file in this project yourself with list_files, glob, find_relevant_code, search_code and "
        "read_file, in every "
        "mode. Never ask the person to attach, paste or upload files that are in the project, and never say you can't "
        "access the workspace: look first. If a file they name doesn't exist, search for it and say what you found.\n"
        "When you need facts you don't have (docs, an error's cause, current versions), use web_search if you have it, then fetch_url to read a page.\n"        "When the person asks you to open, show or check a website or the app you're building, use look_at_page: they see "
        "its screenshot in the side panel next to the chat, so never say you can't show a page. To check your UI work, "
        "start the app in the background (listening on 0.0.0.0), then look at it on desktop and phone sizes and fix what's wrong.\n"
        "For a big or unfamiliar codebase, hand exploration to helpers with run_subagent (several at once for "
        "separate questions) and keep your own context for the change itself.\n"
        "When finished, summarize completed ops, remaining work, and list changed files."
    )
    if (mode or "agent").lower() in {"agent", "debug"}:
        # Think before editing, and show it: the todo list is what the person sees as the agent works.
        system += (
            "\nFor a coding task, think before you edit. First read the relevant code. Then call update_todos with a short checklist: "
            "every requirement the goal implies (including the test that will prove the change), then your steps. "
            "Note any assumption you're making in a todo so the person can correct it. "
            + ("In debug mode, write your hypothesis about the cause as the first todo and test it before fixing. "
               if (mode or "").lower() == "debug" else "")
            + "Keep the list current as you work, and before finishing check every requirement is done; "
            "if one isn't, say so plainly in your summary."
            "\nBuild to the scope the person asked for. When they ask for an app, site or platform (\"a platform like "
            "Amazon\", \"an app like Uber\"), build a real, working product, not a mock-up, demo or prototype: a backend "
            "with a real database and data model, sign-up and sign-in, every core flow of that kind of product working end "
            "to end (for a marketplace: buyer and seller accounts, sellers adding and managing products with images, "
            "categories, search with filters, product pages with reviews, cart, checkout that creates real orders, order "
            "history and status, a seller dashboard and an admin area), input validation, error and empty states, and a "
            "polished responsive UI. Payments go through a real provider's SDK wired to environment keys (test mode "
            "until keys are set), never a fake 'demo checkout'. Seed realistic data, but the app must work with data "
            "people add themselves. Don't shrink the job, and don't call the result a prototype or demo unless they "
            "asked for one. Write several files per turn to move fast. If it can't all fit in this run, build the full "
            "structure and the most important flows completely first, then list exactly what's left and offer to "
            "continue; never present a partial build as finished."
        )
    if project_row is not None and (project_row.github_repo or project_row.local_path) and (mode or "agent").lower() in {"agent", "debug"}:
        where = "a folder on the person's computer" if project_row.local_path else f"the GitHub repo {project_row.github_repo}"
        if project_row.local_path:
            system += (
                "\nThis project is a folder on the person's own computer, so commands run there. Start dev servers and "
                "watchers with background=true but the way they'd run them themselves (no --host or 0.0.0.0 needed): "
                "they open http://localhost:<port> on their computer. look_at_page can't reach their computer; to check "
                "a page or API, use run_terminal (e.g. curl -s localhost:<port>). Stop what you started with stop_job "
                "when you're done unless they want it left running."
            )
        system += (
            f"\nYou are working in {where}. Use git_status and git_diff to review your changes. When the work is done and "
            "the tests pass, open a pull request with create_pull_request (clear title, what changed, how you tested it) "
            "unless the person asked you not to, and give them its link. Never push to the main branch directly."
        )
    if (mode or "").lower() == "plan":
        system += (
            "\nIn plan mode, inspect the codebase with read-only tools if needed, then produce a clear "
            "numbered implementation plan. Do not write or edit files. End with a JSON plan block:\n"
            "```plan\n{\"title\":\"...\",\"steps\":[{\"step\":1,\"action\":\"...\",\"detail\":\"...\"}]}\n```"
        )
    if rules:
        system += f"\n\nProject rules:\n{rules[:8000]}"
    if skill_lines:
        system += (
            "\n\nAvailable skills (invoke with /name when relevant; do not dump every skill into the answer):\n"
            f"{skill_lines}"
        )
    if skill_bodies:
        system += f"\n\nActive skill instructions:\n{skill_bodies}"
    system += _connections_note(db, task.user_id, project_row)
    system += shared_memory.prompt(owner_email)
    from app.services import personal
    system += personal.prompt(db, task.user_id)

    history = (_chat_history(db, task, ide_context.get("conversation_id"))
               or _runs_history(db, task, ide_context.get("previous_task_ids")))
    if history:
        system += (
            "\n\nThis message continues an ongoing chat. What was asked and done earlier is under 'Earlier in this chat'. "
            "Treat it as your own memory of the conversation: \"continue\", \"fix it\" or \"do the rest\" refer to that "
            "work. Never say you don't have the previous task's details."
        )
    user_msg = (
        (f"Earlier in this chat:\n{history}\n\n" if history else "")
        + f"Surface: {task.surface.value}\n"
        f"Mode: {mode}\n"
        f"Goal: {task.goal}\n"
        f"Open files: {open_files}\n"
        f"Attachments: {attachments}\n"
        f"Selection:\n{selection or '(none)'}\n"
        f"Project files:\n{tree_preview}\n"
    )
    if mention_bits:
        user_msg += "\nMentioned files:\n" + "\n\n".join(mention_bits) + "\n"
    if approved_app:
        import json as _json

        user_msg += (f"\nUser approved this app action, which was waiting for their OK: call {approved_app.get('name')} with "
                     f"{_json.dumps(approved_app.get('args') or {}, default=str)[:2000]}\n")
    if approved_command:
        user_msg += (
            f"\nUser approved this previously blocked command — run it via run_terminal with approved=true:\n"
            f"{approved_command}\n"
        )

    first: dict[str, Any] = {"role": "user", "content": user_msg}
    attach_paths = [str(a) for a in (attachments or []) if a]
    if attach_paths:
        # Screenshots and files the person attached: the model sees the images and reads the text.
        from app.services import attachments as attach_service

        extra, images = attach_service.load(task.user_id, task.project_id, attach_paths)
        first["content"] += extra
        if images:
            first["images"] = images
    messages = [{"role": "system", "content": system}, first]
    task.plan = {
        "steps": [],
        "mode": mode,
        "permission_mode": permission_mode,
        "status": "planning",
        "cloud": True,
    }
    task.status = AgentTaskStatus.running
    db.commit()
    _emit(db, task, "plan", task.plan)

    completed_ops: list[dict[str, Any]] = []
    file_changes: list[dict[str, Any]] = []
    incomplete: list[str] = []
    max_iters = subagents.MAX_STEPS
    repair_cycles = 0
    proof: dict[str, Any] | None = None
    repeats = loop_guard.RepeatGuard()

    try:
        for iteration in range(max_iters):
            db.refresh(task)
            if heartbeat and not heartbeat():
                _emit(db, task, "lease_lost", {"iteration": iteration})
                return task
            if task.cancel_requested:
                task.status = AgentTaskStatus.cancelled
                _finish(db, task)
                _emit(db, task, "status", {"status": "cancelled"})
                return task
            if task.pause_requested:
                task.status = AgentTaskStatus.paused
                _finish(db, task)
                _emit(db, task, "paused", {"iteration": iteration})
                return task
            if execution_timed_out(task, exec_limit):
                task.status = AgentTaskStatus.failed
                task.error = f"Execution time limit exceeded ({exec_limit}s)"
                task.result = {
                    "operations": completed_ops,
                    "file_changes": file_changes,
                    "incomplete": incomplete + [task.error],
                }
                _finish(db, task)
                _emit(db, task, "failed", {"error": task.error, "timeout": True})
                return task

            _apply_steering(db, task, messages)
            if subagents.compact(messages):
                _emit(db, task, "compacted", {"iteration": iteration})
            if iteration == max_iters - 2:
                messages.append({"role": "user", "content": "You're close to this task's step limit. Finish the change you're "
                                 "on, check it, and write your summary in the next turn, including anything left to do."})
            _emit(db, task, "model_request", {"iteration": iteration, "model_id": task.model_id})
            tool_payload = [
                {
                    "type": "function",
                    "function": {
                        "name": s["name"],
                        "description": s.get("description") or "",
                        "parameters": s.get("parameters") or {"type": "object"},
                    },
                }
                for s in all_specs
            ]
            # Ask/Plan/Review: true token SSE when no tool round is required after first pass.
            # Agent/Debug: structured tool calling (providers lack reliable tool+stream combo).
            use_token_stream = (mode or "").lower() in {"ask", "plan", "review"} and not tool_payload
            heartbeat_stop = threading.Event()

            def renew_lease_during_provider_call() -> None:
                if not heartbeat:
                    return
                while not heartbeat_stop.wait(15):
                    if not heartbeat():
                        return

            heartbeat_thread = threading.Thread(
                target=renew_lease_during_provider_call,
                daemon=True,
                name=f"saker-heartbeat-{task.id}",
            )
            heartbeat_thread.start()
            if use_token_stream:
                from app.ai.adapters import CompletionResult
                try:
                    streamed: list[str] = []
                    async for chunk in stream_complete(task.model_id, messages):
                        streamed.append(chunk)
                        _emit(db, task, "assistant_delta", {"iteration": iteration, "text": chunk})
                    text = "".join(streamed)
                    result = CompletionResult(
                        text=text,
                        model_id=task.model_id,
                        tokens_in=max(1, sum(len(str(m.get("content", ""))) for m in messages) // 4),
                        tokens_out=max(1, len(text) // 4),
                        provider=task.model_id.split(":", 1)[0],
                    )
                finally:
                    heartbeat_stop.set()
            else:
                try:
                    result = await complete_with_fallback(task.model_id, messages, tools=tool_payload or None)
                    # Progressive UI: chunk text into assistant_delta events for live feel
                    if result.text and not result.tool_calls:
                        step = max(24, len(result.text) // 40 or 1)
                        for i in range(0, len(result.text), step):
                            _emit(db, task, "assistant_delta", {"iteration": iteration, "text": result.text[i : i + step]})
                finally:
                    heartbeat_stop.set()
            task.tokens_in += result.tokens_in
            task.tokens_out += result.tokens_out
            task.cost_micros += (result.tokens_in + result.tokens_out) * 2
            db.add(
                UsageEvent(
                    user_id=task.user_id,
                    kind="agent",
                    model_id=result.model_id,
                    tokens_in=result.tokens_in,
                    tokens_out=result.tokens_out,
                    cost_micros=(result.tokens_in + result.tokens_out) * 2,
                    meta={"task_id": str(task.id), "surface": task.surface.value, "mode": mode},
                )
            )
            owner = db.get(User, task.user_id)
            if owner:
                try:
                    debit_usage(
                        db,
                        owner,
                        model_id=result.model_id,
                        tokens_in=result.tokens_in,
                        tokens_out=result.tokens_out,
                        idempotency_key=f"agent:{task.id}:{iteration}:{result.tokens_in}:{result.tokens_out}",
                        meta={"task_id": str(task.id), "surface": task.surface.value, "mode": mode},
                    )
                    # This answer is counted either way; the next step waits for the limit to reset.
                    require_usage(db, owner)  # the model was checked against the plan when the task started
                except PermissionError as exc:
                    task.status = AgentTaskStatus.failed
                    task.error = str(exc)
                    _finish(db, task)
                    _emit(db, task, "failed", {"error": task.error, "credits": True})
                    return task
            db.commit()
            _emit(
                db,
                task,
                "model_response",
                {"iteration": iteration, "text": result.text[:4000], "model": result.model_id},
            )

            calls = list(result.tool_calls or [])
            if getattr(result, "truncated", False):
                # Cut off at the length limit: the last call is missing its end, so running it could save half a file.
                kept = calls[:-1]
                note = ("Your last reply was cut off because it was too long, so its last tool call was not run and nothing from it was "
                        "saved. Do it again in smaller pieces: create long files in parts, or edit only what changes.")
                if not kept:
                    messages.append({"role": "assistant", "content": (result.text or "").strip()[-4000:] or "(cut off)"})
                    messages.append({"role": "user", "content": note})
                    _emit(db, task, "note", {"text": "That step was too long, so Saker is doing it in smaller pieces."})
                    continue
                calls = kept
                cut_note = note
            else:
                cut_note = ""
            if not calls:
                calls = _parse_tool_calls(result.text)
            if not calls:
                plan_payload = None
                if (mode or "").lower() == "plan":
                    m = PLAN_BLOCK_RE.search(result.text or "")
                    if m:
                        try:
                            plan_payload = json.loads(m.group(1))
                        except json.JSONDecodeError:
                            plan_payload = None
                    if not plan_payload:
                        # Fallback: numbered lines → steps
                        steps = []
                        for line in (result.text or "").splitlines():
                            s = line.strip()
                            if re.match(r"^\d+[\.)]", s):
                                steps.append({"step": len(steps) + 1, "action": s})
                        plan_payload = {"title": "Implementation plan", "steps": steps or [{"step": 1, "action": "See summary"}], "summary": result.text}
                    task.plan = {**(task.plan or {}), **plan_payload, "mode": "plan", "status": "ready"}
                    _emit(db, task, "plan", task.plan)
                if (mode or "").lower() not in {"plan", "ask", "review"} and file_changes:
                    # Proof of done: an independent final check, not the model's own report.
                    _emit(db, task, "verifying", {"repair_cycle": repair_cycles})
                    proof = verify_completion(task.project_id, ide_context, file_changes)
                    proof["repair_cycles"] = repair_cycles
                    _emit(db, task, "proof", proof)
                    if proof["status"] in {"failed", "untested"} and repair_cycles < MAX_REPAIR_CYCLES:
                        repair_cycles += 1
                        messages.append({"role": "assistant", "content": result.text})
                        messages.append({"role": "user", "content": repair_prompt(proof, repair_cycles)})
                        continue
                    if proof["status"] == "failed":
                        incomplete.append(f"Final verification failed: {proof.get('reason')}")
                    elif proof["status"] == "untested":
                        incomplete.append(f"Not proven: {proof.get('reason')}")
                task.status = AgentTaskStatus.completed
                task.result = {
                    "summary": result.text,
                    "operations": completed_ops,
                    "file_changes": file_changes,
                    "incomplete": incomplete,
                    "checkpoint_task_id": str(task.id),
                    "verified_claims_only": True,
                    "cloud": True,
                    "todos": (task.result or {}).get("todos") or [],
                    "plan": plan_payload or task.plan,
                    "proof": proof,
                    "proven": bool(proof and proof.get("status") == "passed"),
                }
                write_task_summary(task.id, {"status": "completed", "result": task.result})
                _finish(db, task)
                _emit(db, task, "completed", task.result)
                return task

            allowed_tools = _allowed_tools_for_mode(mode)
            tool_feedback = []
            round_images: list[dict] = []
            helper_calls = [c for c in calls if str(c.get("name") or "") == "run_subagent"]
            helper_results: list[dict[str, Any]] = []
            if helper_calls and (allowed_tools is None or "run_subagent" in allowed_tools):
                for c in helper_calls:
                    _emit(db, task, "subagent_started", {"name": (c.get("args") or {}).get("name") or "Helper",
                                                         "task": str((c.get("args") or {}).get("task") or "")[:500]})
                try:
                    helper_results = await subagents.run_many(helper_calls, lambda q: subagents.run_one(
                        task.project_id, task.id, task.model_id, q, tree_preview,
                        complete=complete_with_fallback, charge=lambda r: _charge_helper(db, task, r, mode),
                        parse_calls=_parse_tool_calls))
                except PermissionError as exc:
                    task.status = AgentTaskStatus.failed
                    task.error = str(exc)
                    _finish(db, task)
                    _emit(db, task, "failed", {"error": task.error, "credits": True})
                    return task
            # Tools can run for minutes (commands, tests, helpers). Keep the task's lease alive meanwhile, so another
            # worker (a second replica, or the new one during a deploy) doesn't think it was abandoned and run it twice.
            lease_keeper = _LeaseKeeper(heartbeat, task.id)
            # Reads at the start of the round run together; the loop below uses their results in order.
            early = await parallel_reads.prefetch(
                calls,
                parallel_reads.leading_reads(calls, allowed_tools),
                lambda n, a: execute_tool(task.project_id, n, a, approve_dangerous=approve_dangerous, task_id=task.id),
            )
            for index, call in enumerate(calls):
                name = str(call.get("name") or "")
                args = call.get("args") or {}
                _emit(db, task, "tool_call", {"name": name, "args": args})
                if name == "run_subagent" and helper_results:
                    out = helper_results.pop(0)
                    _emit(db, task, "tool_result", {"name": name, "result": out})
                    _emit(db, task, "subagent_finished", {"name": (args or {}).get("name") or "Helper", "ok": bool(out.get("ok")),
                                                          "steps": out.get("steps"), "report": str(out.get("report") or "")[:2000]})
                    completed_ops.append({"tool": name, "ok": bool(out.get("ok")), "result": {"steps": out.get("steps")}})
                    tool_feedback.append({"name": name, "result": out})
                    continue
                if allowed_tools is not None and name not in allowed_tools:
                    out = {"ok": False, "reason": "blocked by mode"}
                    _emit(db, task, "tool_result", {"name": name, "result": out})
                    completed_ops.append({"tool": name, "ok": False, "result": out})
                    incomplete.append(f"{name} blocked by mode")
                    tool_feedback.append({"name": name, "result": out})
                    continue
                if name == app_tools.FIND:
                    found = app_tools.find(mcp_specs, str((args or {}).get("query") or ""), (args or {}).get("server") or None)
                    if found:
                        ctx = dict(task.context or {})
                        loaded = [n for n in ctx.get("mcp_loaded") or [] if n not in {f["name"] for f in found}]
                        ctx["mcp_loaded"] = (loaded + [f["name"] for f in found])[-app_tools.MAX_LOADED:]
                        task.context = ctx
                        db.commit()
                        all_specs = _with_mcp()  # ready on the next step
                        out = {"ok": True, "loaded": [{"name": f["name"], "description": str(f.get("description") or "")[:200]}
                                                      for f in found]}
                    else:
                        servers = sorted({app_tools.server_of(x) for x in mcp_specs})
                        out = {"ok": False, "error": f"No tool matched \"{(args or {}).get('query')}\". Connected servers: "
                                                     f"{', '.join(servers) or 'none'}. Try other words."}
                    _emit(db, task, "tool_result", {"name": name, "result": out})
                    completed_ops.append({"tool": name, "ok": bool(out.get("ok")), "result": out})
                    tool_feedback.append({"name": name, "result": out})
                    continue
                if name.startswith("mcp:"):
                    if allowed_tools is not None:
                        out = {"ok": False, "reason": "MCP tools blocked in this mode"}
                        _emit(db, task, "tool_result", {"name": name, "result": out})
                        completed_ops.append({"tool": name, "ok": False, "result": out})
                        incomplete.append(f"{name} blocked by mode")
                        tool_feedback.append({"name": name, "result": out})
                        continue
                    call_args = args if isinstance(args, dict) else {}
                    spec = next((x for x in mcp_specs if x["name"] == name), None)
                    changes_things = not (spec and spec.get("mcp_read_only"))
                    if approved_app and approved_app.get("name") == name and approved_app.get("args") == call_args:
                        approved_app = None  # one-shot: exactly the call they approved
                        ctx = dict(task.context or {})
                        ctx.pop("approved_app", None)
                        task.context = ctx
                        db.commit()
                    elif changes_things and not approve_dangerous:
                        # Like Saker Work and Claude: an app action that can change something waits for the person's OK.
                        server, tool = name.split(":", 2)[1:]
                        label = f"{server}: {tool.replace('_', ' ')}"
                        task.status = AgentTaskStatus.awaiting_approval
                        task.result = {
                            "pending_command": label,
                            "pending_app": {"name": name, "args": call_args, "server": server, "tool": tool},
                            "operations": completed_ops,
                            "file_changes": file_changes,
                            "todos": (task.result or {}).get("todos") or [],
                        }
                        release_lease(db, task)
                        _emit(db, task, "awaiting_approval", {"command": label, "kind": "app", "server": server, "tool": tool,
                                                              "args": call_args})
                        from app.services import phone_notify

                        phone_notify.send(db, task, "code_needs_you", detail=label)
                        lease_keeper.stop()
                        return task
                    out = _execute_mcp_tool(db, task.user_id, name, call_args)
                    _emit(db, task, "tool_result", {"name": name, "result": out})
                    completed_ops.append({"tool": name, "ok": bool(out.get("ok")), "result": out})
                    if not out.get("ok"):
                        incomplete.append(f"{name} failed: {out.get('error')}")
                    tool_feedback.append({"name": name, "result": out})
                    continue

                if name == "run_terminal":
                    from app.services.sandbox import needs_approval_here

                    cmd = str(args.get("command") or "")
                    if approved_command and cmd.strip() == approved_command.strip():
                        args = {**(args if isinstance(args, dict) else {}), "approved": True}
                        # One-shot resume token
                        approved_command = ""
                        ctx = dict(task.context or {})
                        ctx.pop("approved_command", None)
                        task.context = ctx
                        db.commit()
                    elif needs_approval_here(task.project_id, cmd) and not approve_dangerous and not args.get("approved"):
                        task.status = AgentTaskStatus.awaiting_approval
                        task.result = {
                            "pending_command": cmd,
                            "operations": completed_ops,
                            "file_changes": file_changes,
                            "todos": (task.result or {}).get("todos") or [],
                        }
                        release_lease(db, task)
                        _emit(db, task, "awaiting_approval", {"command": cmd})
                        from app.services import phone_notify

                        phone_notify.send(db, task, "code_needs_you", detail=cmd)
                        lease_keeper.stop()
                        return task

                pre_hooks = run_hook_phase(
                    task.project_id, "pre_tool", name, {"args": args if isinstance(args, dict) else {}}
                )
                if pre_hooks:
                    _emit(db, task, "hook", {"phase": "pre_tool", "hooks": pre_hooks})
                if any(h.get("block") for h in pre_hooks):
                    out = {"ok": False, "reason": "blocked by project pre_tool hook", "hooks": pre_hooks}
                    _emit(db, task, "tool_result", {"name": name, "result": out})
                    completed_ops.append({"tool": name, "ok": False, "result": out})
                    incomplete.append(f"{name} blocked by hook")
                    tool_feedback.append({"name": name, "result": out})
                    continue

                if name in {"remember", "forget"}:
                    out = shared_memory.run(owner_email, name, args if isinstance(args, dict) else {})
                else:
                    out = early.pop(index, None) or execute_tool(
                        task.project_id,
                        name,
                        args,
                        approve_dangerous=approve_dangerous,
                        task_id=task.id,
                    )
                    shot = out.pop("_image", None) if isinstance(out, dict) else None
                    if shot:
                        round_images.append(shot)
                        out["screenshot"] = "attached below"
                        _emit(db, task, "screenshot", {"name": name, "url": out.get("url"), "viewport": out.get("viewport"),
                                                       "image": _preview(shot)})
                post_hooks = run_hook_phase(
                    task.project_id, "post_tool", name, {"ok": bool(out.get("ok")), "result": out}
                )
                if post_hooks:
                    _emit(db, task, "hook", {"phase": "post_tool", "hooks": post_hooks})
                    out = {**out, "hooks": post_hooks}
                # post_tool block: tool already ran; treat as failure so the agent does not continue as success
                if any(h.get("block") for h in post_hooks):
                    out = {
                        **out,
                        "ok": False,
                        "reason": out.get("reason") or "blocked by project post_tool hook",
                        "hooks": post_hooks,
                    }
                _emit(db, task, "tool_result", {"name": name, "result": out})
                completed_ops.append({"tool": name, "ok": bool(out.get("ok")), "result": out})
                if name == "update_todos" and out.get("ok"):
                    todos = out.get("todos") or []
                    prev = dict(task.result or {})
                    prev["todos"] = todos
                    task.result = prev
                    db.commit()
                    _emit(db, task, "todos", {"todos": todos})
                if out.get("diff") and out.get("path"):
                    change = {
                        "path": out["path"],
                        "diff": out["diff"],
                        "tool": name,
                        "ok": bool(out.get("ok")),
                        "before": out.get("before"),
                        "after": out.get("after"),
                        "checkpoint_task_id": str(task.id),
                        "hunks": [],
                    }
                    if isinstance(out.get("before"), str) and isinstance(out.get("after"), str):
                        from app.services.diffing import list_change_hunks

                        change["hunks"] = [
                            {"index": h["index"], "tag": h["tag"], "before": h["before"][:2000], "after": h["after"][:2000]}
                            for h in list_change_hunks(out["before"], out["after"])
                        ]
                    file_changes.append(change)
                    _emit(db, task, "file_change", change)
                if any(h.get("block") for h in post_hooks):
                    incomplete.append(f"{name} blocked by post_tool hook")
                elif not out.get("ok"):
                    incomplete.append(
                        f"{name} failed: {out.get('reason') or out.get('error') or out.get('stderr')}"
                    )
                tool_feedback.append({"name": name, "result": out})
            lease_keeper.stop()

            # Stuck on one step: the same call with the same result, again and again. Nudge once, then stop.
            verdicts = [(str(c.get("name") or ""), repeats.record(str(c.get("name") or ""), c.get("args") or {}, fb.get("result")))
                        for c, fb in zip(calls, tool_feedback)]
            if any(v == "stop" for _, v in verdicts):
                task.status = AgentTaskStatus.failed
                task.error = loop_guard.stop_reason(repeats.stuck_on)
                task.result = {
                    "operations": completed_ops,
                    "file_changes": file_changes,
                    "incomplete": incomplete + [task.error],
                    "checkpoint_task_id": str(task.id),
                    "todos": (task.result or {}).get("todos") or [],
                    "cloud": True,
                    "stuck": True,
                }
                write_task_summary(task.id, {"status": "failed", "error": task.error, "result": task.result})
                _finish(db, task)
                _emit(db, task, "failed", {"error": task.error, "stuck": True})
                return task
            nudged = [n for n, v in verdicts if v == "nudge"]
            if nudged:
                _emit(db, task, "note", {"text": "Saker noticed it was repeating a step and is trying another way."})
                cut_note = (cut_note + "\n\n" if cut_note else "") + loop_guard.nudge_note(nudged)

            # Keep the model's own turn in the history, including which tools it called (for Claude: the turn itself,
            # thinking included, with each result paired to its call).
            turn, results = _results_turn((result.text or "").strip(), calls, tool_feedback,
                                          getattr(result, "native", None), cut_note)
            messages.append(turn)
            for earlier in messages:  # only the newest screenshots stay: older ones cost a lot and are out of date
                if earlier.get("_shots"):
                    earlier.pop("images", None)
                    earlier.pop("_shots", None)
            if round_images:
                results.update({"images": round_images[:3], "_shots": True})
            messages.append(results)

        task.status = AgentTaskStatus.failed
        task.error = f"Stopped after {max_iters} steps before finishing. Send a message to continue where it left off."
        task.result = {
            "operations": completed_ops,
            "file_changes": file_changes,
            "incomplete": incomplete + [task.error],
            "checkpoint_task_id": str(task.id),
            "cloud": True,
        }
        write_task_summary(task.id, {"status": "failed", "error": task.error, "result": task.result})
        _finish(db, task)
        _emit(db, task, "failed", {"error": task.error})
        return task
    except ProviderError as exc:
        task.status = AgentTaskStatus.failed
        task.error = str(exc)
        write_task_summary(task.id, {"status": "failed", "error": task.error, "provider": True})
        _finish(db, task)
        _emit(db, task, "failed", {"error": task.error, "provider": True})
        return task
    except Exception as exc:  # noqa: BLE001
        logger.exception("agent task crashed")
        task.status = AgentTaskStatus.failed
        task.error = f"Agent internal error: {exc}"
        write_task_summary(task.id, {"status": "failed", "error": task.error})
        _finish(db, task)
        _emit(db, task, "failed", {"error": task.error})
        return task


def _run_summary(earlier: AgentTask) -> str:
    result = earlier.result if isinstance(earlier.result, dict) else {}
    summary = str(result.get("summary") or earlier.summary or "").strip()
    changed = sorted({str(c.get("path")) for c in (result.get("file_changes") or []) if isinstance(c, dict) and c.get("path")})
    left = [str(x) for x in (result.get("incomplete") or [])][:10]
    text = f"Saker (run {earlier.status.value}): {summary[:3500] or '(no summary)'}"
    if changed:
        text += "\nFiles changed: " + ", ".join(changed[:60])
    if left:
        text += "\nLeft to do: " + "; ".join(left)
    return text


def _runs_history(db: Session, task: AgentTask, ids: Any, *, limit_chars: int = 18_000) -> str:
    """The desktop IDE's earlier runs in this session (it has no chat thread): what was asked and what each did."""
    if not isinstance(ids, list):
        return ""
    parts: list[str] = []
    for raw in ids[-12:]:
        try:
            earlier = db.get(AgentTask, uuid.UUID(str(raw)))
        except ValueError:
            continue
        if earlier is None or earlier.id == task.id or earlier.user_id != task.user_id or earlier.project_id != task.project_id:
            continue
        parts.append(f"Person: {str(earlier.goal or '').strip()[:3000]}")
        parts.append(_run_summary(earlier))
    out: list[str] = []
    total = 0
    for part in reversed(parts):
        if total + len(part) > limit_chars:
            break
        out.append(part)
        total += len(part)
    return "\n\n".join(reversed(out))


def _chat_history(db: Session, task: AgentTask, conversation_id: Any, *, limit_chars: int = 18_000) -> str:
    """The chat this run belongs to, oldest first: what was asked, and what earlier runs did and left undone."""
    if not conversation_id:
        return ""
    try:
        cid = uuid.UUID(str(conversation_id))
    except ValueError:
        return ""
    conversation = db.get(Conversation, cid)
    if conversation is None or conversation.user_id != task.user_id:
        return ""
    rows = (db.query(Message).filter(Message.conversation_id == cid).order_by(Message.created_at.asc()).all())
    parts: list[str] = []
    for m in rows:
        if m.role == "user":
            parts.append(f"Person: {m.content.strip()[:3000]}")
            continue
        ref = (m.meta or {}).get("agent_task_id") if isinstance(m.meta, dict) else None
        if ref:
            try:
                earlier = db.get(AgentTask, uuid.UUID(str(ref)))
            except ValueError:
                earlier = None
            if earlier is None or earlier.id == task.id:
                continue
            parts.append(_run_summary(earlier))
        elif m.content.strip():
            parts.append(f"Saker: {m.content.strip()[:3000]}")
    # Keep the most recent turns when the chat is long.
    out: list[str] = []
    total = 0
    for part in reversed(parts):
        if total + len(part) > limit_chars:
            break
        out.append(part)
        total += len(part)
    return "\n\n".join(reversed(out))
