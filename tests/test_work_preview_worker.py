"""Safety checks for the manually invoked, credential-suppressed UI fixture worker."""
import sqlite3

import pytest
import work_preview_worker as preview


def _fixture(tmp_path, monkeypatch, *, username="finance-preview", owner="finance-preview"):
    monkeypatch.setattr(preview, "PREVIEW_PARENT", tmp_path)
    root = tmp_path / "falcon-tests-preview-check"
    root.mkdir()
    with sqlite3.connect(root / "falcon.db") as connection:
        connection.execute("CREATE TABLE users(username TEXT)")
        connection.execute("INSERT INTO users VALUES (?)", (username,))
        for table in ("work_jobs", "agent_tasks"):
            connection.execute(f"CREATE TABLE {table}(username TEXT)")
            connection.execute(f"INSERT INTO {table} VALUES (?)", (owner,))
    return root


def test_preview_worker_accepts_only_named_fixture_storage(tmp_path, monkeypatch):
    root = _fixture(tmp_path, monkeypatch)
    assert preview.validate_preview_root(str(root)) == root.resolve()
    with pytest.raises(ValueError, match="explicitly named"):
        preview.validate_preview_root(str(tmp_path))


@pytest.mark.parametrize("username,owner", [("other", "finance-preview"), ("finance-preview", "other")])
def test_preview_worker_refuses_nonfixture_account_or_another_accounts_work(tmp_path, monkeypatch, username, owner):
    root = _fixture(tmp_path, monkeypatch, username=username, owner=owner)
    with pytest.raises(ValueError):
        preview.validate_preview_root(str(root))
