import uuid

from app.agent.tools import execute_tool
from app.services.diffing import apply_replacement, unified_diff
from app.services.files import ensure_seed_files, write_file


def test_unified_diff_and_edit_tool(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()
    pid = uuid.uuid4()
    tid = uuid.uuid4()
    ensure_seed_files(pid, "Demo")
    write_file(pid, "src/main.py", "def main():\n    return 1\n")

    before = "def main():\n    return 1\n"
    after, n = apply_replacement(before, "return 1", "return 2")
    assert n == 1
    assert "return 2" in after
    assert "a/src/main.py" in unified_diff("src/main.py", before, after)

    edited = execute_tool(
        pid,
        "edit_file",
        {"path": "src/main.py", "old_string": "return 1", "new_string": "return 42"},
        task_id=tid,
    )
    assert edited["ok"] is True
    assert "return 42" in edited["diff"]

    globbed = execute_tool(pid, "glob", {"pattern": "**/*.py"})
    assert globbed["ok"] is True
    assert any(p.endswith("main.py") for p in globbed["matches"])
