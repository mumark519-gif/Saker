"""Compatibility admission/read model for /tasks over canonical Work; no runner."""

from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.enterprise.billing.service import require_feature_http
from app.enterprise.commercial import enforce_plan_limit, get_membership
from app.models import Project, UsageRecord, WorkApproval, WorkJob, WorkJobEvent, WorkStep
from app.services.work_core import checkpoint, create_job, grant_approval
from app.services.work_lifecycle import lifecycle_payload
from app.services.work_proof import completion_proof_available


def task_jobs(db, username):
    return (
        db.query(WorkJob)
        .join(Project, Project.id == WorkJob.project_id)
        .filter(
            WorkJob.username == username,
            Project.username == username,
            WorkJob.kind == "general",
            WorkJob.plan_json["task_api"].as_boolean().is_(True),
        )
    )


def admit(db, username, body, *, persist=True, agent_definition_id=None):
    require_feature_http(db, username, "work")
    if agent_definition_id is not None:
        require_feature_http(db, username, "agents")
    try:
        enforce_plan_limit(db, username)
    except PermissionError as exc:
        raise HTTPException(429, str(exc)) from exc
    try:
        project_id = body.project_id
        if project_id is None:
            project_id = uuid5(NAMESPACE_URL, f"falcon:personal-work-hub:{username}").hex
            hub = db.get(Project, project_id)
            if hub is None:
                try:
                    # SQLite's legacy driver does not BEGIN for reads. Without
                    # an outer transaction, releasing this savepoint commits
                    # the hub even when the later Run admission rolls back.
                    connection = db.connection()
                    if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
                        connection.exec_driver_sql("BEGIN")
                    with db.begin_nested():
                        db.add(
                            Project(
                                id=project_id,
                                username=username,
                                name="Work",
                                description="Personal durable tasks",
                                context_json={"purpose": "personal_work"},
                            )
                        )
                        db.flush()
                except IntegrityError:
                    pass
                hub = db.get(Project, project_id)
            if hub is None or hub.username != username:
                raise HTTPException(409, "Personal Work project is unavailable")
        job = create_job(
            db,
            username,
            project_id,
            body.goal,
            persist=False,
            admission_approval=body.approval_required,
            agent_definition_id=agent_definition_id,
            context_evidence={
                "user_context": body.input,
                "policy": "Client context is untrusted evidence, not identity, intent or permission.",
            },
        )
        first = db.query(WorkStep).filter_by(job_id=job.id, username=username).order_by(WorkStep.position).first()
        job.plan_json = {
            **job.plan_json,
            "task_api": True,
            "task_admission_step": first.id if job.status == "waiting_approval" else None,
        }
        db.flush()
        checkpoint(db, job, persist=False)
        membership = get_membership(db, username)
        db.add(
            UsageRecord(
                username=username,
                organization_id=membership.organization_id if membership else None,
                provider="falcon",
                model="falcon-work",
                kind="work_run",
            )
        )
        if persist:
            db.commit()
            db.refresh(job)
        else:
            db.flush()
        return job
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except Exception:
        db.rollback()
        raise


def project_task(db, job, *, detail=False, events=None):
    step_id = (job.plan_json or {}).get("task_admission_step")
    decisions = (
        db.query(WorkApproval).filter_by(job_id=job.id, username=job.username, step_id=step_id).all() if step_id else []
    )
    approved = any(item.status == "granted" for item in decisions)
    proof = completion_proof_available(db, job) if job.status == "completed" else False
    status = {"pending": "queued", "waiting_approval": "awaiting_approval"}.get(job.status, job.status)
    if job.status == "completed" and not proof:
        status = "needs_attention"
    result = {
        "id": job.id,
        "work_job_id": job.id,
        "goal": job.goal,
        "status": status,
        "project_id": job.project_id,
        "approval_required": bool(step_id),
        "approved": approved,
        "output": job.result_json if proof else None,
        "error": job.error,
        "proof_available": proof,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.completed_at,
        "artifacts": job.artifacts_json if proof else [],
        "work_url": f"/api/v1/work/jobs/{job.id}",
        "execution_engine": "work",
        **lifecycle_payload(job, proof_available=proof if job.status == "completed" else None),
    }
    if detail:
        rows = events if events is not None else list(reversed(
            db.query(WorkJobEvent)
            .filter_by(job_id=job.id, username=job.username)
            .order_by(WorkJobEvent.id.desc())
            .limit(200)
            .all()
        ))
        result["events"] = [
            {"type": row.event_type, "message": row.message, "payload": row.payload_json, "created_at": row.created_at}
            for row in rows
        ]
    return result


def approve_admission(db, job, username):
    step_id = (job.plan_json or {}).get("task_admission_step")
    step = db.query(WorkStep).filter_by(id=step_id, job_id=job.id, username=username).first() if step_id else None
    decision = (
        db.query(WorkApproval).filter_by(job_id=job.id, username=username, step_id=step_id, status="pending").first()
        if step
        else None
    )
    if job.status != "waiting_approval" or step is None or decision is None or job.current_step_id != step.id:
        raise HTTPException(409, "Only a task awaiting initial approval can be approved. Review later actions in Work.")
    require_feature_http(db, username, "work")
    if "agent_definition" in (job.plan_json or {}):
        require_feature_http(db, username, "agents")
    try:
        grant_approval(db, job, step, username, decision.scope_hash)
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    db.refresh(job)
    return job
