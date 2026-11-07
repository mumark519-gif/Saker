from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_editable_artifact_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'editable-artifacts.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        names = set(inspect(engine).get_table_names())
        assert {"editable_artifacts", "editable_artifact_versions"} <= names
        command.downgrade(config, "0012_connector_actions")
        names = set(inspect(engine).get_table_names())
        assert not {"editable_artifacts", "editable_artifact_versions"}.intersection(names)
        command.upgrade(config, "head")
        columns = {item["name"] for item in inspect(engine).get_columns("editable_artifacts")}
        assert {"content", "current_version", "project_id", "kind"} <= columns
    finally:
        engine.dispose()
