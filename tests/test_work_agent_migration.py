from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_work_and_agent_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'work-agent-migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    names = {"work_sessions", "work_actions", "agent_definitions"}
    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        assert names <= set(inspect(engine).get_table_names())
        assert {"username", "project_id"} <= {
            index["column_names"][0] for index in inspect(engine).get_indexes("agent_definitions")
        }
        command.downgrade(config, "0008_code_workspaces")
        assert not names.intersection(inspect(engine).get_table_names())
        command.upgrade(config, "head")
        assert names <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
