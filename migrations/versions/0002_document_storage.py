"""Add document storage and chat attachment tables.

Revision ID: 0002_document_storage
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_document_storage"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_files",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("original_filename", sa.String(), nullable=False),
        sa.Column("stored_filename", sa.String(), nullable=False),
        sa.Column("storage_key", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=True),
        sa.Column("extension", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(), nullable=False, server_default="processing"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("text_content", sa.Text(), nullable=True),
        sa.Column("extracted_characters", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_document_files_username", "document_files", ["username"])
    op.create_index("ix_document_files_storage_key", "document_files", ["storage_key"], unique=True)
    op.create_index("ix_document_files_extension", "document_files", ["extension"])
    op.create_index("ix_document_files_status", "document_files", ["status"])
    op.create_index("ix_document_files_created_at", "document_files", ["created_at"])

    op.create_table(
        "chat_document_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("chat_id", sa.Integer(), sa.ForeignKey("chats.id"), nullable=False),
        sa.Column("document_id", sa.String(), sa.ForeignKey("document_files.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_chat_document_attachments_id", "chat_document_attachments", ["id"])
    op.create_index("ix_chat_document_attachments_username", "chat_document_attachments", ["username"])
    op.create_index("ix_chat_document_attachments_chat_id", "chat_document_attachments", ["chat_id"])
    op.create_index("ix_chat_document_attachments_document_id", "chat_document_attachments", ["document_id"])
    op.create_index("ix_chat_document_attachments_created_at", "chat_document_attachments", ["created_at"])


def downgrade() -> None:
    op.drop_table("chat_document_attachments")
    op.drop_table("document_files")
