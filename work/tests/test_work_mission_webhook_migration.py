from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_mission_webhook_migration_round_trip(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'mission-webhook.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        assert "webhook_secret_hash" in {column["name"] for column in inspect(engine).get_columns("work_missions")}
        command.downgrade(config, "0030_runtime_heartbeats")
        assert "webhook_secret_hash" not in {column["name"] for column in inspect(engine).get_columns("work_missions")}
        command.upgrade(config, "head")
        assert "webhook_secret_hash" in {column["name"] for column in inspect(engine).get_columns("work_missions")}
    finally:
        engine.dispose()
