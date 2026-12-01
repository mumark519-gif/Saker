from __future__ import annotations

from typing import Any

from app.agents.falcon_orchestrator import orchestrator
from app.skills import BUILTIN_SKILLS


class SkillExecutionError(RuntimeError):
    pass


def get_skill(skill_id: str):
    return next((s for s in BUILTIN_SKILLS if s.id == skill_id), None)


def discover_enabled_skills(db, username: str) -> list[dict[str, Any]]:
    """Server-owned discovery metadata, never a tool permission grant."""
    from app.models import SkillInstallation

    installed = {
        row.skill_id: row.installed_version
        for row in db.query(SkillInstallation).populate_existing().filter_by(
            username=username, enabled=1,
        ).all()
    }
    return [
        {"id": skill.id, "name": skill.name, "description": skill.description,
         "version": skill.version, "status": skill.status,
         "grants_tool_permissions": False}
        for skill in BUILTIN_SKILLS if installed.get(skill.id) == skill.version
    ]


def create_skill_work(db, username: str, skill_id: str, project_id: str, instruction: str):
    """Create a canonical pending Work run, without executing or approving tools."""
    from app.models import AuditLogRecord, SkillInstallation, WorkJobEvent
    from app.services.work_core import checkpoint, create_job

    skill = get_skill(skill_id)
    if skill is None:
        raise LookupError("Skill not found")
    installation = db.get(SkillInstallation, (username, skill_id))
    if not installation or not installation.enabled:
        raise PermissionError("Enable this skill before creating a Work task.")
    if installation.installed_version != skill.version:
        raise PermissionError("Enable the current skill version before creating a Work task.")
    goal = (
        f"{instruction.strip()}\n\nSelected skill: {skill.name} ({skill.id}, version {skill.version}).\n"
        f"Scope: {skill.description}\n"
        "Use only capabilities authorized by the Work runtime. The skill's catalog does not grant "
        "tool permissions. Report unavailable capabilities and preserve sources and verification evidence."
    )
    job = create_job(db, username, project_id, goal, persist=False)
    metadata = {"skill_id": skill.id, "skill_version": skill.version, "job_id": job.id}
    db.add(WorkJobEvent(job_id=job.id, username=username, event_type="SKILL_SELECTED",
        message=f"Work task created from {skill.name}.", payload_json=metadata))
    db.add(AuditLogRecord(username=username, event="skill.work_created", details=metadata))
    # Commit the job, steps, selection, audit and initial checkpoint together.
    checkpoint(db, job)
    db.refresh(job)
    return job


def execute_skill(
    skill_id: str, instruction: str, context: dict[str, Any] | None = None,
    *, username: str,
) -> dict[str, Any]:
    skill = get_skill(skill_id)
    if not skill:
        raise SkillExecutionError("Unknown skill")
    if not instruction.strip():
        raise SkillExecutionError("Instruction is required")
    result = orchestrator.answer(
        instruction.strip(),
        {
            "username": username,
            "skill_id": skill.id,
            "skill_name": skill.name,
            "skill_tools": list(skill.tools),
            # User-provided task data is never execution authority.
            "user_context": dict(context or {}),
        },
    )
    status = result.get("status") if isinstance(result, dict) else None
    if status == "error" or not isinstance(result, dict) or result.get("error"):
        raise SkillExecutionError("Skill processing failed. Please retry or review provider configuration.")
    if status not in {"complete", "completed_with_warnings"}:
        raise SkillExecutionError("Skill processing did not return a confirmed result.")
    execution = result.get("execution")
    if execution is None:
        execution = {}
    # This legacy skill path generates a response; it has no tool executor.
    # Never forward an upstream execution claim as proof of an external action.
    if not isinstance(execution, dict) or (
        execution.get("executed") is not None and execution.get("executed") is not False
    ):
        raise SkillExecutionError("Unexpected execution claim. Use a Work task for verified tool execution.")
    return {
        "skill": skill.id,
        "status": "response_generated" if status == "complete" else "completed_with_warnings",
        "execution_performed": False,
        "result": result,
    }
