from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_map_trip_migration_round_trip(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'maps-migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        assert {"map_trips", "map_layers"} <= set(inspect(engine).get_table_names())
        command.downgrade(config, "0027_news_story_revisions")
        assert not {"map_trips", "map_layers"}.intersection(inspect(engine).get_table_names())
        command.upgrade(config, "head")
        assert {"map_trips", "map_layers"} <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
