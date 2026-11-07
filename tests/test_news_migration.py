from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_news_upgrade_downgrade_and_reupgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'news-migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        news_tables = {"news_stories", "news_saved_stories", "news_feed_states", "news_alerts", "news_alert_events", "news_story_revisions"}
        assert news_tables <= set(inspect(engine).get_table_names())
        command.downgrade(config, "0024_work_mission_schedule")
        assert not news_tables.intersection(
            inspect(engine).get_table_names()
        )
        command.upgrade(config, "head")
        assert news_tables <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
