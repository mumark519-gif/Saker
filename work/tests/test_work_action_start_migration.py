from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_work_action_start_migration_roundtrip(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'work-action-start.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        assert "started_at" in {column["name"] for column in inspect(engine).get_columns("work_actions")}
        command.downgrade(config, "0033_finance_retry_schedule")
        assert "started_at" not in {column["name"] for column in inspect(engine).get_columns("work_actions")}
        command.upgrade(config, "head")
        assert "started_at" in {column["name"] for column in inspect(engine).get_columns("work_actions")}
    finally:
        engine.dispose()
