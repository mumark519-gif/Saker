"""Find code by what it's about (Cursor's @codebase), and the IDE's runs remember the earlier ones."""
import uuid

from app.agent import tools
from app.agent.engine import _runs_history
from app.db import SessionLocal
from app.models import AgentTask, AgentTaskStatus, Project, User
from app.services import code_index, files


def _project(tmp_files: dict[str, str]) -> uuid.UUID:
    pid = uuid.uuid4()
    for path, text in tmp_files.items():
        files.write_file(pid, path, text)
    return pid


def test_finds_the_code_about_something_without_exact_text():
    pid = _project({
        "app/routers/billing.py": "def confirm_payment(order):\n    paddle.verify(order.transaction_id)\n    order.paid = True\n",
        "app/routers/auth.py": "def login(user, password):\n    if too_many_attempts(user): raise RateLimited()\n",
        "app/ui/Button.tsx": "export function PrimaryButton() { return null }\n",
        "package-lock.json": '{"payment": "payment payment"}',
    })
    hits = code_index.search(pid, "where are payments confirmed")
    assert hits and hits[0]["path"] == "app/routers/billing.py" and hits[0]["lines"].startswith("1-")
    assert all(h["path"] != "package-lock.json" for h in hits)
    assert code_index.search(pid, "login rate limiting")[0]["path"] == "app/routers/auth.py"
    # camelCase and snake_case are split: "primary button" finds PrimaryButton.
    assert code_index.search(pid, "primary button")[0]["path"] == "app/ui/Button.tsx"
    # A changed file is picked up.
    files.write_file(pid, "app/jobs/refunds.py", "def refund_payment(order):\n    order.refunded = True\n")
    assert any(h["path"] == "app/jobs/refunds.py" for h in code_index.search(pid, "refund"))
    out = tools.execute_tool(pid, "find_relevant_code", {"query": "payments"})
    assert out["ok"] and out["results"][0]["path"].endswith(".py")


def test_tokens_split_identifiers_and_drop_noise():
    t = set(code_index.tokens("getUserProfile load_user_profile the HTTPServer payments confirmed"))
    assert {"getuserprofile", "user", "profile", "load", "httpserver", "server", "payment", "confirm"} <= t
    assert "the" not in t and "get" not in t


def test_ide_runs_remember_earlier_runs(auth_client):
    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="ide")
        db.add(project)
        db.flush()
        first = AgentTask(user_id=user.id, project_id=project.id, goal="Add a dark mode", model_id="m",
                          status=AgentTaskStatus.completed, result={"summary": "Added dark mode toggle",
                                                                    "file_changes": [{"path": "src/theme.ts"}]})
        elsewhere = Project(owner_id=user.id, name="other")
        db.add(elsewhere)
        db.flush()
        other = AgentTask(user_id=user.id, project_id=elsewhere.id, goal="secret", model_id="m")
        now = AgentTask(user_id=user.id, project_id=project.id, goal="continue", model_id="m")
        db.add_all([first, other, now])
        db.commit()
        text = _runs_history(db, now, [str(first.id), str(other.id), "not-an-id", str(now.id)])
        assert "Add a dark mode" in text and "Added dark mode toggle" in text and "src/theme.ts" in text
        assert "secret" not in text
        assert _runs_history(db, now, None) == ""
