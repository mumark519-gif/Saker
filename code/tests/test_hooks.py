import json
import uuid

from app.services.hooks import load_hooks, run_hook_phase


def test_hooks_block(tmp_path, monkeypatch):
    import app.services.hooks as hooks_mod

    pid = uuid.uuid4()
    root = tmp_path / str(pid)
    root.mkdir()
    monkeypatch.setattr(hooks_mod, "project_root", lambda _pid: root)
    hooks_dir = root / ".kernel"
    hooks_dir.mkdir(parents=True)
    (hooks_dir / "hooks.json").write_text(
        json.dumps({"pre_tool": [{"match": "run_terminal", "block": True, "message": "no"}], "post_tool": []}),
        encoding="utf-8",
    )
    data = load_hooks(pid)
    assert len(data["pre_tool"]) == 1
    fired = run_hook_phase(pid, "pre_tool", "run_terminal", {})
    assert fired and fired[0]["block"] is True
    assert run_hook_phase(pid, "pre_tool", "read_file", {}) == []


def test_post_tool_block(tmp_path, monkeypatch):
    import app.services.hooks as hooks_mod

    pid = uuid.uuid4()
    root = tmp_path / str(pid)
    root.mkdir()
    monkeypatch.setattr(hooks_mod, "project_root", lambda _pid: root)
    hooks_dir = root / ".kernel"
    hooks_dir.mkdir(parents=True)
    (hooks_dir / "hooks.json").write_text(
        json.dumps(
            {
                "pre_tool": [],
                "post_tool": [{"match": "write_file", "block": True, "message": "audit fail"}],
            }
        ),
        encoding="utf-8",
    )
    fired = run_hook_phase(pid, "post_tool", "write_file", {"ok": True})
    assert fired and fired[0]["block"] is True
    assert fired[0]["message"] == "audit fail"
    assert run_hook_phase(pid, "post_tool", "read_file", {}) == []
