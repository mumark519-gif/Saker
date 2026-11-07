"""Read-only operational overview of the canonical account/Hub Work objects."""
from datetime import datetime, timezone

from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.models import ConnectorInstallation, EditableArtifact, Project, WorkJob, WorkMission
from app.services.connector_service import connection_summary
from app.services.work_proof import completion_proof_available

PREVIEW_LIMIT = 5
PROOF_INSPECTION_LIMIT = 10


def _status_counts(query, model) -> dict:
    return {status: count for status, count in query.with_entities(model.status, func.count(model.id)).group_by(model.status).all()}


def _preview(query, serialize, offset: int = 0) -> dict:
    total = query.count()
    return {"items": [serialize(row) for row in query.offset(offset).limit(PREVIEW_LIMIT).all()],
            "total": total, "has_more": total > offset + PREVIEW_LIMIT,
            "offset": offset, "limit": PREVIEW_LIMIT}


def overview(db: Session, username: str, project_id: str | None = None, attention_offset: int = 0) -> dict:
    if not 0 <= attention_offset <= 10000:
        raise ValueError("Invalid attention page")
    if project_id and db.query(Project).filter_by(id=project_id, username=username).first() is None:
        raise LookupError("Hub not found")
    jobs = db.query(WorkJob).join(Project, Project.id == WorkJob.project_id).filter(
        WorkJob.username == username, Project.username == username,
    )
    missions = db.query(WorkMission).join(Project, Project.id == WorkMission.project_id).filter(
        WorkMission.username == username, Project.username == username,
    )
    # Unassigned account Deliverables are allowed, but a corrupted/foreign Hub
    # reference cannot expand visibility, even if the row's username matches.
    deliverables = db.query(EditableArtifact).outerjoin(Project, Project.id == EditableArtifact.project_id).filter(
        EditableArtifact.username == username,
        or_(EditableArtifact.project_id.is_(None), Project.username == username),
    )
    if project_id:
        jobs = jobs.filter(WorkJob.project_id == project_id)
        missions = missions.filter(WorkMission.project_id == project_id)
        deliverables = deliverables.filter(EditableArtifact.project_id == project_id)

    attention = jobs.filter(WorkJob.status.notin_(("completed", "cancelled"))).order_by(
        case((WorkJob.status == "waiting_approval", 0), else_=1), WorkJob.updated_at.desc(), WorkJob.id.desc(),
    )
    active_missions = missions.filter(WorkMission.status == "active").order_by(WorkMission.updated_at.desc(), WorkMission.id.desc())
    upcoming = missions.filter(WorkMission.status == "active", WorkMission.next_run_at.is_not(None)).order_by(
        WorkMission.next_run_at.asc(), WorkMission.id.asc(),
    )
    completed = jobs.filter(WorkJob.status == "completed").order_by(WorkJob.completed_at.desc(), WorkJob.id.desc())
    # Verify only a bounded candidate window. Never label a raw completed row as
    # Proof-backed or mutate it to repair missing evidence in this read endpoint.
    candidates = completed.limit(PROOF_INSPECTION_LIMIT + 1).all()
    inspected = candidates[:PROOF_INSPECTION_LIMIT]
    verified = [job for job in inspected if completion_proof_available(db, job)]

    def run_summary(job):
        return {"id": job.id, "project_id": job.project_id, "title": job.title or job.goal,
                "status": job.status, "updated_at": job.updated_at}

    def mission_summary(mission):
        return {"id": mission.id, "project_id": mission.project_id, "title": mission.title,
                "status": mission.status, "next_run_at": mission.next_run_at,
                "schedule_cron": mission.schedule_cron,
                "run_once_at": (mission.policy_json or {}).get("run_once_at"),
                "deadline_at": (mission.policy_json or {}).get("deadline_at")}

    # These are installation records, not successful provider health checks or
    # Hub permission grants. Exclude credentials and all untrusted metadata.
    connections = db.query(ConnectorInstallation).filter_by(username=username)
    if project_id:
        connections = connections.filter(ConnectorInstallation.id.is_(None))
    return {
        "as_of": datetime.now(timezone.utc), "project_id": project_id,
        "run_status_counts": _status_counts(jobs, WorkJob),
        "mission_status_counts": _status_counts(missions, WorkMission),
        "attention_runs": _preview(attention, run_summary, attention_offset),
        "active_missions": _preview(active_missions, mission_summary),
        "upcoming_missions": _preview(upcoming, mission_summary),
        "recent_proof": {"items": [{**run_summary(job), "completed_at": job.completed_at} for job in verified[:PREVIEW_LIMIT]],
                         "inspected": len(inspected), "withheld": len(inspected) - len(verified),
                         "has_more": len(candidates) > PROOF_INSPECTION_LIMIT or len(verified) > PREVIEW_LIMIT},
        "recent_deliverables": _preview(deliverables.order_by(EditableArtifact.updated_at.desc(), EditableArtifact.id.desc()),
                                       lambda row: {"id": row.id, "project_id": row.project_id, "title": row.title,
                                                    "kind": row.kind, "version": row.current_version, "updated_at": row.updated_at}),
        "connections": _preview(connections.order_by(ConnectorInstallation.updated_at.desc(), ConnectorInstallation.id.desc()),
                                lambda row: {"connector_id": row.connector_id,
                                             "status": connection_summary(row.connector_id, row)["connection_status"],
                                             "updated_at": row.updated_at}),
    }
