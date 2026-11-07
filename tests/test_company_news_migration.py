from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_company_news_entity_migration(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'entities.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        assert {"finance_company_entities", "news_story_company_mentions"} <= set(inspect(engine).get_table_names())
        command.downgrade(config, "0037_plugin_installations")
        assert "finance_company_entities" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        assert "news_story_company_mentions" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
