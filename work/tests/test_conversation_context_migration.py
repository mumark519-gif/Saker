from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_context_migration_preserves_existing_chats(tmp_path,monkeypatch):
    url=f"sqlite:///{(tmp_path/'context.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL",url)
    config=Config("alembic.ini")
    engine=create_engine(url)
    try:
        command.upgrade(config,"0038_company_news_entities")
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO chats (id,username,title) VALUES (77,'legacy-owner','Existing conversation')"))
        command.upgrade(config,"head")
        with engine.connect() as connection:
            row=connection.execute(text("SELECT title,context_json FROM chats WHERE id=77")).one()
            assert row.title=="Existing conversation" and row.context_json=="{}"
        command.downgrade(config,"0038_company_news_entities")
        assert "context_json" not in {column["name"] for column in inspect(engine).get_columns("chats")}
        command.upgrade(config,"head")
        with engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM chats WHERE id=77")).scalar()==1
    finally:
        engine.dispose()
