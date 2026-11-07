"""Project/folder knowledge organization and index lifecycle metadata."""

import sqlalchemy as sa
from alembic import op

revision = "0011_knowledge_library"
down_revision = "0010_research_runs"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("document_files") as batch:
        batch.add_column(sa.Column("project_id", sa.String(), nullable=True))
        batch.add_column(sa.Column("folder", sa.String(), nullable=False, server_default=""))
        batch.add_column(sa.Column("index_revision", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("indexed_at", sa.DateTime(), nullable=True))
        batch.create_foreign_key("fk_document_files_project", "projects", ["project_id"], ["id"])
        batch.create_index("ix_document_files_project_id", ["project_id"])
        batch.create_index("ix_document_files_folder", ["folder"])


def downgrade():
    with op.batch_alter_table("document_files") as batch:
        batch.drop_index("ix_document_files_folder")
        batch.drop_index("ix_document_files_project_id")
        batch.drop_constraint("fk_document_files_project", type_="foreignkey")
        batch.drop_column("indexed_at")
        batch.drop_column("index_revision")
        batch.drop_column("folder")
        batch.drop_column("project_id")
