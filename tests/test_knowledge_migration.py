from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_knowledge_library_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'knowledge-migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        columns = {item["name"] for item in inspect(engine).get_columns("document_files")}
        assert {"project_id", "folder", "index_revision", "indexed_at"} <= columns
        command.downgrade(config, "0010_research_runs")
        columns = {item["name"] for item in inspect(engine).get_columns("document_files")}
        assert not {"project_id", "folder", "index_revision", "indexed_at"}.intersection(columns)
        command.upgrade(config, "head")
        columns = {item["name"] for item in inspect(engine).get_columns("document_files")}
        assert {"project_id", "folder", "index_revision", "indexed_at"} <= columns
    finally:
        engine.dispose()
