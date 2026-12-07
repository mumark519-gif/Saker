"""A long conversation keeps working: every message you send gets its own steps and budget, like Claude."""
from __future__ import annotations

from auth_support import _auth
from test_media_editing import FakeModel, _tool

from app.services import agent_loop


class Recording(FakeModel):
    def __call__(self, **kw):
        out = super().__call__(**{k: v for k, v in kw.items() if k != "tool_choice"})
        self.calls[-1]["tool_choice"] = kw.get("tool_choice")
        return out


def test_a_new_message_gets_fresh_steps_after_a_long_conversation(client, monkeypatch):
    from billing_support import grant_paid_code

    from app.database import SessionLocal
    from app.models import WorkJob

    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "News", "description": ""}).json()
    model = Recording([[{"type": "text", "text": "NBC's top story is X."}]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Open NBC", "engine": "agent"}).json()
    client.post(f"/work/jobs/{job['id']}/run", headers=headers)

    # As if the first message had used 30 steps and most of its budget.
    with SessionLocal() as db:
        row = db.get(WorkJob, job["id"])
        row.consumed_json = {**(row.consumed_json or {}), "model_calls": 30, "total_cost_usd": 0.70}
        db.commit()

    model.turns += [[_tool("web_search", {"query": "BBC top story"}, "s1")], [{"type": "text", "text": "BBC's top story is Y."}]]
    monkeypatch.setattr(agent_loop, "run_tool", lambda db, job, name, args: ("Results", {"summary": "BBC"}))
    done = client.post(f"/work/jobs/{job['id']}/agent/reply", headers=headers, json={"text": "Open BBC"}).json()
    assert done["status"] == "completed", done.get("error")
    # The second message could use tools (no forced wrap-up) and answered.
    assert model.calls[1]["tool_choice"] is None and "web_search" in model.calls[1]["tools"]
    assert "BBC's top story is Y." in str(done["agent"]["transcript"])


def test_a_very_long_conversation_still_has_a_safety_cap(client, monkeypatch):
    from billing_support import grant_paid_code

    from app.database import SessionLocal
    from app.models import WorkJob

    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "News", "description": ""}).json()
    model = Recording([[{"type": "text", "text": "Done."}]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Hi", "engine": "agent"}).json()
    client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    with SessionLocal() as db:
        row = db.get(WorkJob, job["id"])
        row.consumed_json = {**(row.consumed_json or {}), "total_cost_usd": agent_loop.MAX_CONVERSATION_COST_USD * 1.2}
        db.commit()
    done = client.post(f"/work/jobs/{job['id']}/agent/reply", headers=headers, json={"text": "More"}).json()
    assert "Start a new task to keep going" in str(done["agent"]["transcript"])
