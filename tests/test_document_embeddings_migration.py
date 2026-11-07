import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

REQUIRED_COLUMNS = {
    "id",
    "username",
    "document_id",
    "chunk_index",
    "text_content",
    "metadata_json",
    "embedding",
    "created_at",
}


def _compatible_table(metadata):
    return sa.Table(
        "document_embeddings",
        metadata,
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("document_id", sa.String(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("text_content", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("embedding", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime()),
    )


def test_document_embeddings_migration_round_trip(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'document-embeddings.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        inspector = inspect(engine)
        assert REQUIRED_COLUMNS <= {
            item["name"] for item in inspector.get_columns("document_embeddings")
        }
        assert {
            "ix_document_embeddings_username",
            "ix_document_embeddings_document_id",
            "ix_document_embeddings_created_at",
            "ix_document_embeddings_owner_document",
        } <= {item["name"] for item in inspector.get_indexes("document_embeddings")}

        command.downgrade(config, "0045_chat_sources")
        assert "document_embeddings" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        assert "document_embeddings" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_migration_adopts_compatible_table_created_by_runtime(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'preexisting-embeddings.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    engine = create_engine(url)
    try:
        command.upgrade(config, "0045_chat_sources")
        metadata = sa.MetaData()
        _compatible_table(metadata)
        metadata.create_all(engine)

        command.upgrade(config, "head")
        inspector = inspect(engine)
        assert REQUIRED_COLUMNS <= {
            item["name"] for item in inspector.get_columns("document_embeddings")
        }
        assert "ix_document_embeddings_owner_document" in {
            item["name"] for item in inspector.get_indexes("document_embeddings")
        }
    finally:
        engine.dispose()
