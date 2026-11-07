"""Research domain projection over canonical Work jobs; no execution loop."""
import math
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.intelligence.planning import ExecutionPlan, PlanStep
from app.models import AuditLogRecord, Project, ResearchRunRecord, WorkJob, WorkJobEvent, WorkStep
from app.services.research_operation import search_queries, validate_search_plan
from app.services.runtime_heartbeat import worker_availability
from app.services.work_core import checkpoint, create_job
from app.services.work_proof import general_proof_available
from app.services.work_runner import is_active, observed_at


def _numeric_fields(value: object, keys: tuple[str, ...]) -> dict:
    if not isinstance(value, dict):
        return {}
    return {key: value[key] for key in keys if key in value
            and isinstance(value[key], (int, float)) and not isinstance(value[key], bool)
            and math.isfinite(value[key]) and value[key] >= 0}


def revise_search_plan(db: Session, row: ResearchRunRecord, queries: list[str], expected_version: int) -> None:
    selected = validate_search_plan(queries)
    job = linked_job(db, row)
    if job is None:
        raise HTTPException(409, "This report has no canonical Research Run")
    # Serialize with worker claim/mutations before touching executable inputs.
    claimed = db.execute(update(WorkJob).where(
        WorkJob.id == job.id, WorkJob.username == row.username,
        WorkJob.version == expected_version, WorkJob.status.in_(("pending", "queued", "paused")),
        WorkJob.cancel_requested == 0,
        or_(WorkJob.runner_token.is_(None), WorkJob.runner_lease_expires_at <= observed_at()),
    ).values(version=WorkJob.version + 1, updated_at=observed_at()).execution_options(synchronize_session="fetch"))
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Pause and refresh the Run before editing its search plan")
    step = db.query(WorkStep).filter_by(job_id=job.id, username=row.username, capability="research").one()
    if step.status != "pending" or step.attempts or job.proof_json:
        db.rollback()
        raise HTTPException(409, "Source collection has already started; its evidence cannot be overwritten")
    previous = (step.input_json or {}).get("search_queries") or row.search_queries_json or []
    step.input_json = {**(step.input_json or {}), "search_queries": selected}
    row.search_queries_json = selected
    db.add(AuditLogRecord(username=row.username, event="research.plan.revised",
                          details={"work_job_id": job.id, "version": expected_version + 1}))
    db.add(WorkJobEvent(job_id=job.id, username=row.username, event_type="RESEARCH_PLAN_REVISED",
                       message="Owner revised the saved search plan before source collection.",
                       payload_json={"previous_queries": previous, "search_queries": selected,
                                     "version": expected_version + 1}))
    try:
        checkpoint(db, job, persist=False)
        db.commit()
    except Exception:
        db.rollback()
        raise


def personal_research_hub(db: Session, username: str) -> Project:
    """Compatibility context for callers without a Hub; one owner-scoped identity."""
    hub_id = uuid5(NAMESPACE_URL, f"falcon:personal-research-hub:{username}").hex
    hub = db.get(Project, hub_id)
    if hub is None:
        try:
            with db.begin_nested():
                hub = Project(id=hub_id, username=username, name="Research",
                              description="Personal durable research investigations",
                              context_json={"purpose": "personal_research"})
                db.add(hub)
                db.flush()
                db.add(AuditLogRecord(username=username, event="research.hub.created",
                                      details={"project_id": hub_id}))
        except IntegrityError:
            hub = db.get(Project, hub_id)
    if hub is None or hub.username != username:
        raise LookupError("Personal Research Hub is unavailable")
    return hub


def enqueue_research(db: Session, username: str, project_id: str, query: str, mode: str,
                     *, queries: list[str] | None = None) -> ResearchRunRecord:
    selected_queries = validate_search_plan(queries) if queries is not None else search_queries(query, mode)
    plan = ExecutionPlan(id=uuid4().hex, goal=query, domain="research", steps=[
        PlanStep(id="sources", action="Explore sources and assemble evidence", kind="tool", tool="research",
                 success_criteria=["Sources, citations and report are observed"]),
        PlanStep(id="verify", action="Independently verify observed research steps", kind="verification",
                 depends_on=["sources"], success_criteria=["Observed steps pass verification"]),
        PlanStep(id="deliverable", action="Save the sourced report as an editable Deliverable", kind="artifact", tool="research_report",
                 depends_on=["verify"], success_criteria=["Saved report version matches verified evidence"]),
        PlanStep(id="verify_deliverable", action="Verify saved report and research provenance", kind="verification",
                 depends_on=["deliverable"], success_criteria=["Persisted source and report versions agree"]),
        PlanStep(id="report", action="Assemble verified completion report", kind="synthesis",
                 depends_on=["verify_deliverable"], success_criteria=["Completion is verified"]),
    ], success_criteria=["Sourced research report with canonical verification"])
    job = create_job(db, username, project_id, query, persist=False, execution_plan=plan)
    # Sessions disable autoflush; persist the pending plan steps before lookup.
    db.flush()
    step = db.query(WorkStep).filter_by(job_id=job.id, capability="research").one()
    step.input_json = {"goal": query, "mode": mode, "search_queries": selected_queries}
    # The domain record uses its Run's identity; legacy records keep their own
    # identity and remain readable without requiring a speculative DB rename.
    row = ResearchRunRecord(id=job.id, username=username, project_id=project_id,
                            query=query, mode=mode, status="queued", progress=0,
                            search_queries_json=selected_queries)
    db.add(row)
    # Admission must not leave executable work behind when its durable initial
    # checkpoint fails. Persist the domain record, plan, Trail and checkpoint
    # together before the background worker can observe the Run.
    try:
        checkpoint(db, job, persist=False)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return row


def linked_job(db: Session, row: ResearchRunRecord) -> WorkJob | None:
    """Resolve only this owner's canonical Research Run, not legacy IDs."""
    job = db.query(WorkJob).filter_by(
        id=row.id, username=row.username, project_id=row.project_id,
    ).first()
    if job is None or not isinstance(job.plan_json, dict) or job.plan_json.get("domain") != "research":
        return None
    return job


def project_run(db: Session, row: ResearchRunRecord) -> dict:
    """Read persisted Work evidence without a second execution/state machine."""
    job = linked_job(db, row)
    if job is None:
        return {"work_job_id": None}
    steps = db.query(WorkStep).filter_by(job_id=job.id, username=row.username).order_by(WorkStep.position).all()
    source_step = next((step for step in steps if step.capability == "research"), None)
    result = (source_step.result_json or {}) if source_step else {}
    proof_available = general_proof_available(db, job, steps=steps)
    status = {"pending": "queued", "waiting_approval": "waiting_for_decision"}.get(job.status, job.status)
    if status == "completed" and not proof_available:
        status = "needs_attention"
    progress = int(100 * sum(step.status == "completed" for step in steps) / len(steps)) if steps else 0
    projection = {
        "work_job_id": job.id, "status": status, "progress": progress,
        "version": job.version,
        "worker_active": is_active(job),
        "pause_requested": bool(job.pause_requested),
        "execution_service": worker_availability(db),
        "budget": _numeric_fields(job.budget_json, ("max_tool_calls", "max_model_calls", "max_runtime_seconds",
                                                    "max_model_cost_usd", "max_total_cost_usd", "max_retries", "max_repair_cycles")),
        "consumed": _numeric_fields(job.consumed_json, ("tool_calls", "model_calls", "model_cost_usd", "total_cost_usd",
                                                        "retries", "repair_cycles")),
        "steps": [{"id": step.id, "title": step.title, "kind": step.kind, "status": step.status,
                   "attempts": step.attempts, "max_attempts": step.max_attempts,
                   "started_at": step.started_at, "completed_at": step.completed_at,
                   "verified": isinstance(step.verification_json, dict) and step.verification_json.get("verified") is True,
                   "error": "This step needs attention. Inspect the linked Run for recovery." if step.error else None}
                  for step in steps],
        "plan_revision_allowed": bool(job.status in {"pending", "queued", "paused"}
                                      and not job.cancel_requested and not is_active(job) and not job.proof_json
                                      and source_step and source_step.status == "pending" and not source_step.attempts),
        "proof_available": proof_available,
        "deliverables": job.artifacts_json or [],
        "updated_at": job.updated_at, "completed_at": job.completed_at,
        "error": ("Research did not complete. Inspect the linked Run for recovery options."
                  if status in {"failed", "blocked", "needs_attention"} else None),
    }
    if source_step and source_step.status == "completed" and isinstance(result, dict):
        for name in ("search_queries", "sources", "evidence", "citations", "contradictions", "report_markdown", "warnings"):
            if name in result:
                projection[name] = result[name]
    return projection
