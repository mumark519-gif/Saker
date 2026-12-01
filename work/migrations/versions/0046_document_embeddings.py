"""Replace vulnerable process-local vector storage with tenant-scoped durable embeddings."""

import sqlalchemy as sa
from alembic import op

revision = "0046_document_embeddings"
down_revision = "0045_chat_sources"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    required = {
        "id", "username", "document_id", "chunk_index", "text_content",
        "metadata_json", "embedding", "created_at",
    }
    if "document_embeddings" in inspector.get_table_names():
        observed = {column["name"] for column in inspector.get_columns("document_embeddings")}
        if not required.issubset(observed):
            raise RuntimeError(
                "Existing document_embeddings schema is incompatible; restore or reconcile it before upgrading."
            )
    else:
        op.create_table(
            "document_embeddings",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("username", sa.String(), nullable=False),
            sa.Column("document_id", sa.String(), nullable=False),
            sa.Column("chunk_index", sa.Integer(), nullable=False),
            sa.Column("text_content", sa.Text(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("embedding", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes("document_embeddings")}
    for name, columns in (
        ("ix_document_embeddings_username", ["username"]),
        ("ix_document_embeddings_document_id", ["document_id"]),
        ("ix_document_embeddings_created_at", ["created_at"]),
        ("ix_document_embeddings_owner_document", ["username", "document_id"]),
    ):
        if name not in indexes:
            op.create_index(name, "document_embeddings", columns)


def downgrade():
    op.drop_index("ix_document_embeddings_owner_document", table_name="document_embeddings")
    op.drop_index("ix_document_embeddings_created_at", table_name="document_embeddings")
    op.drop_index("ix_document_embeddings_document_id", table_name="document_embeddings")
    op.drop_index("ix_document_embeddings_username", table_name="document_embeddings")
    op.drop_table("document_embeddings")
