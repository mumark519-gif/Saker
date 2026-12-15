"""A run started from a chat knows what was asked and done earlier in it ("continue" works)."""
import uuid

from app.agent import tools
from app.agent.engine import _chat_history
from app.db import SessionLocal
from app.models import AgentTask, AgentTaskStatus, Conversation, Message, Project, User


def test_a_new_run_sees_the_earlier_runs_in_its_chat(auth_client):
    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="shop")
        db.add(project)
        db.flush()
        first = AgentTask(user_id=user.id, project_id=project.id, goal="Create a platform like amazon", model_id="m",
                          status=AgentTaskStatus.completed,
                          result={"summary": "Built Marketlane storefront", "file_changes": [{"path": "src/app.mjs"}],
                                  "incomplete": ["Seller dashboard"]})
        later = AgentTask(user_id=user.id, project_id=project.id, goal="Continue", model_id="m")
        db.add_all([first, later])
        db.flush()
        c = Conversation(user_id=user.id, project_id=project.id, title="Amazon", model_id="m")
        db.add(c)
        db.flush()
        db.add(Message(conversation_id=c.id, role="user", content="Create a platform like amazon"))
        db.commit()
        db.add(Message(conversation_id=c.id, role="assistant", content="", meta={"agent_task_id": str(first.id)}))
        db.commit()
        text = _chat_history(db, later, str(c.id))
        assert "Create a platform like amazon" in text and "Built Marketlane storefront" in text
        assert "src/app.mjs" in text and "Seller dashboard" in text
        # Someone else's chat is never read.
        stranger = AgentTask(user_id=uuid.uuid4(), project_id=project.id, goal="x", model_id="m")
        assert _chat_history(db, stranger, str(c.id)) == ""


def test_the_agent_stays_out_of_sakers_undo_data():
    pid = uuid.uuid4()
    out = tools.execute_tool(pid, "read_file", {"path": ".saker/checkpoints/x/meta.json"})
    assert out["ok"] is False
