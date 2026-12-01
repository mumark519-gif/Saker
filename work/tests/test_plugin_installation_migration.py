from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_plugin_installation_migration(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'plugins.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        inspector = inspect(engine)
        assert "plugin_installations" in inspector.get_table_names()
        assert set(inspector.get_pk_constraint("plugin_installations")["constrained_columns"]) == {"username", "plugin_id"}
        command.downgrade(config, "0036_work_run_pause")
        assert "plugin_installations" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()
