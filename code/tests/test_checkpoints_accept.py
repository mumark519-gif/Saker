import uuid

from app.services.checkpoints import accept_checkpoint, list_checkpoints, restore_checkpoint, save_file_checkpoint
from app.services.files import ensure_seed_files, project_root, write_file


def test_accept_drops_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()
    pid = uuid.uuid4()
    tid = uuid.uuid4()
    ensure_seed_files(pid, "T")
    write_file(pid, "note.txt", "v1")
    save_file_checkpoint(pid, tid, "note.txt", "v1")
    write_file(pid, "note.txt", "v2")

    out = accept_checkpoint(pid, tid, path="note.txt")
    assert "note.txt" in out["accepted"]
    assert "note.txt" not in out["remaining"]

    # Reject after accept must fail (snapshot gone)
    try:
        restore_checkpoint(pid, tid, path="note.txt")
        raised = False
    except FileNotFoundError:
        raised = True
    assert raised
    assert (project_root(pid) / "note.txt").read_text(encoding="utf-8") == "v2"
    cps = list_checkpoints(pid)
    assert any(c.get("task_id") == str(tid) for c in cps)
