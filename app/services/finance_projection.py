"""Finance read model over canonical Work; never executes or copies job state."""
from datetime import timezone

from sqlalchemy.orm import Session

from app.models import Project, WorkJob, WorkJobEvent, WorkStep
from app.services.work_proof import general_proof_available
from app.services.work_runner import is_active


def finance_jobs(db: Session, username: str):
    return db.query(WorkJob).join(Project, Project.id == WorkJob.project_id).filter(
        WorkJob.username == username, Project.username == username,
        WorkJob.kind == "general", WorkJob.plan_json["domain"].as_string() == "finance",
        db.query(WorkStep.id).filter(
            WorkStep.job_id == WorkJob.id, WorkStep.username == username,
            WorkStep.capability == "finance",
        ).exists(),
    )


def project_finance_run(db: Session, job: WorkJob, *, detail: bool = False) -> dict:
    steps = db.query(WorkStep).filter_by(job_id=job.id, username=job.username).order_by(WorkStep.position).all()
    source = next(step for step in steps if step.capability == "finance")
    verified = general_proof_available(db, job, steps=steps)
    status = "needs_attention" if job.status == "completed" and not verified else {"pending": "queued"}.get(job.status, job.status)
    output = None
    if status == "completed" and isinstance(source.result_json, dict):
        artifacts = []
        for item in job.artifacts_json or []:
            if not isinstance(item, dict):
                continue
            editable = type(item.get("version")) is int
            artifacts.append({
                "artifact_id": item["id"],
                "name": f"{item['id']}.md" if editable else item["title"],
                "type": item["kind"],
                "download": (f"/api/v1/artifacts/editable/{item['id']}/export/md" if editable else item["url"]),
                **({"size_bytes": item["size"]} if "size" in item else {}),
            })
        output = {**source.result_json, "artifacts": artifacts}
    events = []
    if detail:
        # A bounded latest Trail, ordered chronologically; no entire job history load.
        rows = db.query(WorkJobEvent).filter_by(job_id=job.id, username=job.username).order_by(
            WorkJobEvent.id.desc(),
        ).limit(200).all()
        events = [{"type": row.event_type, "message": row.message, "payload": row.payload_json,
                   "created_at": row.created_at} for row in reversed(rows)]
    return {
        "id": job.id, "work_job_id": job.id, "goal": job.goal, "status": status,
        "project_id": job.project_id, "stalled": False,
        "retry_of": (job.plan_json or {}).get("retry_of"),
        "revision_of": (job.plan_json or {}).get("revision_of"),
        "retry_after": (job.retry_after.replace(tzinfo=job.retry_after.tzinfo or timezone.utc).astimezone(timezone.utc)
                        if job.retry_after is not None else None),
        "retry_count": max(source.attempts - 1, 0),
        "output": output, "error": job.error,
        "created_at": job.created_at, "updated_at": job.updated_at,
        "started_at": job.started_at, "finished_at": job.completed_at,
        "events": events, "proof_available": verified, "worker_active": is_active(job),
        "primary_symbol": (source.input_json or {}).get("finance_request", {}).get("primary_symbol"),
    }
