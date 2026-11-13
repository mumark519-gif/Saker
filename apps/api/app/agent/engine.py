from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.agent.tools import execute_tool, tool_specs
from app.ai.adapters import ProviderError, complete_with_fallback
from app.models import AgentEvent, AgentTask, AgentTaskStatus, UsageEvent
from app.services import files as file_service
from app.services.rules import load_project_rules

logger = logging.getLogger(__name__)

TOOL_CALL_RE = re.compile(r"```tool\s*(\{.*?\})\s*```", re.S)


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


async def run_agent_task(db: Session, task_id: uuid.UUID, *, approve_dangerous: bool = False) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if not task:
        raise ValueError("task not found")
    if task.cancel_requested:
        task.status = AgentTaskStatus.cancelled
        db.commit()
        return task

    task.status = AgentTaskStatus.planning
    db.commit()
    _emit(db, task, "status", {"status": "planning", "surface": task.surface.value})

    tree = file_service.list_tree(task.project_id)
    tree_preview = "\n".join(e["path"] for e in tree[:120])
    ide_context = task.context or {}
    selection = ide_context.get("selection")
    open_files = ide_context.get("open_files") or []
    mentions = ide_context.get("mentions") or []
    mode = ide_context.get("mode") or "agent"
    rules = load_project_rules(task.project_id)

    system = (
        "You are the Kernel shared coding agent used by Kernel Agent and Kernel IDE.\n"
        "Prefer edit_file for surgical changes; use write_file for new files.\n"
        "Use glob/search_code before large edits. Use run_terminal for tests.\n"
        "Emit tool calls EXACTLY as:\n"
        "```tool\n{\"name\":\"read_file\",\"args\":{\"path\":\"src/main.py\"}}\n```\n"
        f"Tools: {json.dumps(tool_specs())}\n"
        "Never claim a file was modified, tests passed, or commands ran unless a tool result confirms success.\n"
        "When finished, summarize completed ops, remaining work, and list changed files."
    )
    if rules:
        system += f"\n\nProject rules:\n{rules[:8000]}"

    user = (
        f"Surface: {task.surface.value}\n"
        f"Mode: {mode}\n"
        f"Goal: {task.goal}\n"
        f"Open files: {open_files}\n"
        f"@mentions: {mentions}\n"
        f"Selection:\n{selection or '(none)'}\n"
        f"Project files:\n{tree_preview}\n"
    )

    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    task.plan = {
        "steps": [
            {"step": 1, "action": "inspect"},
            {"step": 2, "action": "edit"},
            {"step": 3, "action": "verify"},
        ],
        "mode": mode,
    }
    task.status = AgentTaskStatus.running
    db.commit()
    _emit(db, task, "plan", task.plan)

    completed_ops: list[dict[str, Any]] = []
    file_changes: list[dict[str, Any]] = []
    incomplete: list[str] = []
    max_iters = 10

    try:
        for iteration in range(max_iters):
            db.refresh(task)
            if task.cancel_requested:
                task.status = AgentTaskStatus.cancelled
                db.commit()
                _emit(db, task, "status", {"status": "cancelled"})
                return task

            _emit(db, task, "model_request", {"iteration": iteration, "model_id": task.model_id})
            result = await complete_with_fallback(task.model_id, messages)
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
            db.commit()
            _emit(db, task, "model_response", {"iteration": iteration, "text": result.text[:4000], "model": result.model_id})

            calls = _parse_tool_calls(result.text)
            if not calls:
                task.status = AgentTaskStatus.completed
                task.result = {
                    "summary": result.text,
                    "operations": completed_ops,
                    "file_changes": file_changes,
                    "incomplete": incomplete,
                    "checkpoint_task_id": str(task.id),
                    "verified_claims_only": True,
                }
                db.commit()
                _emit(db, task, "completed", task.result)
                return task

            tool_feedback = []
            for call in calls:
                name = str(call.get("name") or "")
                args = call.get("args") or {}
                _emit(db, task, "tool_call", {"name": name, "args": args})
                if name == "run_terminal":
                    from app.services.sandbox import needs_approval

                    cmd = str(args.get("command") or "")
                    if needs_approval(cmd) and not approve_dangerous and not args.get("approved"):
                        task.status = AgentTaskStatus.awaiting_approval
                        task.result = {
                            "pending_command": cmd,
                            "operations": completed_ops,
                            "file_changes": file_changes,
                        }
                        db.commit()
                        _emit(db, task, "awaiting_approval", {"command": cmd})
                        return task

                out = execute_tool(
                    task.project_id,
                    name,
                    args,
                    approve_dangerous=approve_dangerous,
                    task_id=task.id,
                )
                _emit(db, task, "tool_result", {"name": name, "result": out})
                completed_ops.append({"tool": name, "ok": bool(out.get("ok")), "result": out})
                if out.get("diff") and out.get("path"):
                    change = {"path": out["path"], "diff": out["diff"], "tool": name, "ok": bool(out.get("ok"))}
                    file_changes.append(change)
                    _emit(db, task, "file_change", change)
                if not out.get("ok"):
                    incomplete.append(f"{name} failed: {out.get('reason') or out.get('error') or out.get('stderr')}")
                tool_feedback.append({"name": name, "result": out})

            messages.append({"role": "assistant", "content": result.text})
            messages.append(
                {
                    "role": "user",
                    "content": "Tool results (JSON). Continue or finish with a summary.\n"
                    + json.dumps(tool_feedback)[:14000],
                }
            )

        task.status = AgentTaskStatus.failed
        task.error = "Max iterations reached before completion"
        task.result = {
            "operations": completed_ops,
            "file_changes": file_changes,
            "incomplete": incomplete + [task.error],
            "checkpoint_task_id": str(task.id),
        }
        db.commit()
        _emit(db, task, "failed", {"error": task.error})
        return task
    except ProviderError as exc:
        task.status = AgentTaskStatus.failed
        task.error = str(exc)
        db.commit()
        _emit(db, task, "failed", {"error": task.error, "provider": True})
        return task
    except Exception as exc:  # noqa: BLE001
        logger.exception("agent task crashed")
        task.status = AgentTaskStatus.failed
        task.error = f"Agent internal error: {exc}"
        db.commit()
        _emit(db, task, "failed", {"error": task.error})
        return task
