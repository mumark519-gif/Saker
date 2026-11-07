"""Persist connector installations and encrypted integration credentials."""
import sqlalchemy as sa
from alembic import op

revision="0004_integrations_and_skills"
down_revision="0003_platform_completion"
branch_labels=None
depends_on=None

def upgrade():
    op.create_table(
        "connector_installations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("connector_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("secret_blob", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_connector_installations_username", "connector_installations", ["username"])
    op.create_index("ix_connector_installations_connector_id", "connector_installations", ["connector_id"])

def downgrade():
    op.drop_table("connector_installations")
