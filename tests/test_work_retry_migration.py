import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_work_retry_migration_preserves_rows_and_fences_unsafe_downgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'work-retry.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "0041_run_notifications")
        with engine.begin() as db:
            db.execute(text("INSERT INTO projects (id, username, name, context_json) VALUES ('p', 'owner', 'Project', '{}')"))
            db.execute(text("INSERT INTO work_jobs (id, username, project_id, goal, status, plan_json, tools_used_json, artifacts_json, version, cancel_requested) VALUES ('j', 'owner', 'p', 'Analysis', 'pending', '{}', '[]', '[]', 1, 0)"))
        command.upgrade(config, "head")
        assert "retry_after" in {column["name"] for column in inspect(engine).get_columns("work_jobs")}
        assert "ix_work_jobs_retry_after" in {index["name"] for index in inspect(engine).get_indexes("work_jobs")}
        with engine.begin() as db:
            assert db.execute(text("SELECT retry_after FROM work_jobs WHERE id='j'")).scalar() is None
            db.execute(text("UPDATE work_jobs SET retry_after='2099-01-01 00:00:00' WHERE id='j'"))
        with pytest.raises(RuntimeError, match="retries are scheduled"):
            command.downgrade(config, "0041_run_notifications")
        with engine.begin() as db:
            db.execute(text("UPDATE work_jobs SET retry_after=NULL WHERE id='j'"))
        command.downgrade(config, "0041_run_notifications")
        assert "retry_after" not in {column["name"] for column in inspect(engine).get_columns("work_jobs")}
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert db.execute(text("SELECT goal FROM work_jobs WHERE id='j'")).scalar() == "Analysis"
    finally:
        engine.dispose()
