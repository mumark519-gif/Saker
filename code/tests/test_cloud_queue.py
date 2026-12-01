from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from app.models import AgentSurface, AgentTask, AgentTaskStatus, Project
from app.services.queue import (
    claim_next_task,
    heartbeat,
    recover_stale_leases,
    request_pause,
    resume_task,
)


def _seed_project(db, user):
    project = Project(owner_id=user.id, name="Cloud", description="")
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def test_enqueue_claim_heartbeat_and_cancel(auth_client, client):
    # auth_client registers a user via cookie session
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        assert user is not None
        project = _seed_project(db, user)

    res = auth_client.post(
        "/api/agent/tasks",
        json={
            "project_id": str(project.id),
            "goal": "Add a hello function",
            "model_id": "openai:gpt-4o-mini",
            "surface": "agent",
            "context": {"mode": "plan"},
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "queued"
    assert body["cloud"] is True
    task_id = body["id"]

    cloud = auth_client.get("/api/agent/cloud")
    assert cloud.status_code == 200
    assert cloud.json()["browser_independent"] is True
    assert cloud.json()["active_tasks"] >= 1

    with SessionLocal() as db:
        claimed = claim_next_task(db, worker_id="test-worker", lease_seconds=30)
        assert claimed is not None
        assert str(claimed.id) == task_id
        assert claimed.worker_id == "test-worker"
        assert claimed.lease_owner
        owner = claimed.lease_owner
        ok = heartbeat(
            db,
            claimed.id,
            worker_id="test-worker",
            lease_owner=owner,
            lease_seconds=30,
        )
        assert ok is True

    paused = auth_client.post(f"/api/agent/tasks/{task_id}/pause")
    assert paused.status_code == 200
    # may be pause_requested while claimed/running; cancel should still work
    cancelled = auth_client.post(f"/api/agent/tasks/{task_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["cancel_requested"] is True or cancelled.json()["status"] == "cancelled"


def test_lease_recovery_requeues_abandoned_task(auth_client):
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = _seed_project(db, user)
        task = AgentTask(
            user_id=user.id,
            project_id=project.id,
            surface=AgentSurface.agent,
            goal="Recover me",
            status=AgentTaskStatus.running,
            model_id="openai:gpt-4o-mini",
            worker_id="dead-worker",
            lease_owner="old",
            lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=5),
            attempt=1,
            cloud=True,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        tid = task.id

        n = recover_stale_leases(db, max_attempts=3)
        assert n >= 1
        task = db.get(AgentTask, tid)
        assert task is not None
        assert task.status == AgentTaskStatus.queued
        assert task.worker_id is None

        claimed = claim_next_task(db, worker_id="fresh-worker", lease_seconds=30)
        assert claimed is not None
        assert claimed.id == tid
        assert claimed.attempt == 2


def test_pause_resume_cycle(auth_client):
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = _seed_project(db, user)
        task = AgentTask(
            user_id=user.id,
            project_id=project.id,
            surface=AgentSurface.ide,
            goal="Pauseable",
            status=AgentTaskStatus.queued,
            model_id="openai:gpt-4o-mini",
            cloud=True,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        request_pause(db, task)
        db.refresh(task)
        assert task.status == AgentTaskStatus.paused
        resume_task(db, task)
        db.refresh(task)
        assert task.status == AgentTaskStatus.queued
        assert task.pause_requested is False
