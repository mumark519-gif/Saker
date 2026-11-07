"""Legacy messages retain no fabricated receipt; rollback cannot erase evidence."""
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_chat_sources_upgrade_and_guarded_downgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'chat-sources.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "0044_connector_binding")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO conversations (id, username, role, message) VALUES (1, 'owner', 'assistant', 'preserved')"))
        command.upgrade(config, "head")
        assert "sources_json" in {column["name"] for column in inspect(engine).get_columns("conversations")}
        with engine.begin() as connection:
            assert connection.execute(text("SELECT message, sources_json FROM conversations WHERE id=1")).one() == ("preserved", None)
            connection.execute(text("UPDATE conversations SET sources_json=:sources WHERE id=1"), {"sources": '[{"url":"https://example.com"}]'})
        with pytest.raises(RuntimeError, match="Chat source receipts"):
            command.downgrade(config, "0044_connector_binding")
        with engine.begin() as connection:
            assert connection.execute(text("SELECT sources_json FROM conversations WHERE id=1")).scalar()
            connection.execute(text("UPDATE conversations SET sources_json=NULL WHERE id=1"))
        command.downgrade(config, "0044_connector_binding")
        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert connection.execute(text("SELECT message FROM conversations WHERE id=1")).scalar() == "preserved"
    finally:
        engine.dispose()
