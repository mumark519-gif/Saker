from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_connector_actions_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'connector-actions.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        assert "connector_actions" in inspect(engine).get_table_names()
        command.downgrade(config, "0011_knowledge_library")
        assert "connector_actions" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        columns = {item["name"] for item in inspect(engine).get_columns("connector_actions")}
        assert {"parameters_json", "result_json", "approved_at", "completed_at"} <= columns
    finally:
        engine.dispose()
