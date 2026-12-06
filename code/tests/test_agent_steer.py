"""Talk to an agent while it works: the message reaches the model before its next step."""

import uuid

from fastapi.testclient import TestClient

from app.agent.engine import _apply_steering
from app.db import SessionLocal
from app.main import app
from app.models import AgentEvent, AgentTask, AgentTaskStatus

client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    email = f"steer-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "S"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    return {"X-CSRF-Token": login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""}


def test_steer_running_task_and_engine_reads_it_once():
    h = _auth_headers()
    pid = client.post("/api/projects", json={"name": "p", "description": ""}, headers=h).json()["id"]
    task = client.post("/api/agent/tasks", json={"project_id": pid, "goal": "fix the bug", "model_id": "auto"}, headers=h)
    assert task.status_code == 200, task.text
    tid = task.json()["id"]
    r = client.post(f"/api/agent/tasks/{tid}/steer", json={"text": "Use the v2 API, not v1"}, headers=h)
    assert r.status_code == 200
    with SessionLocal() as db:
        t = db.get(AgentTask, uuid.UUID(tid))
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "goal"}]
        _apply_steering(db, t, messages)
        assert len(messages) == 2 and "Use the v2 API, not v1" in messages[-1]["content"]
        _apply_steering(db, t, messages)  # consumed: not added twice
        assert messages[-1]["content"].count("v2 API") == 1
        messages.append({"role": "assistant", "content": "working"})
        db.add(AgentEvent(task_id=t.id, kind="steer", payload={"text": "also add a test", "consumed": False}))
        db.commit()
        _apply_steering(db, t, messages)
        assert messages[-1] == {"role": "user", "content": messages[-1]["content"]} and "also add a test" in messages[-1]["content"]
        t.status = AgentTaskStatus.completed
        db.commit()
    done = client.post(f"/api/agent/tasks/{tid}/steer", json={"text": "late"}, headers=h)
    assert done.status_code == 409
