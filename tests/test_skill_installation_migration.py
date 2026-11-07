from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_skill_installation_migration_round_trip(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'skills.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        assert "skill_installations" in inspect(engine).get_table_names()
        assert set(inspect(engine).get_pk_constraint("skill_installations")["constrained_columns"]) == {"username", "skill_id"}
        command.downgrade(config, "0031_work_mission_webhook")
        assert "skill_installations" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        assert "skill_installations" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
