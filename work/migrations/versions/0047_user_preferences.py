"""Persist account-scoped custom instructions."""
import sqlalchemy as sa
from alembic import op

revision = "0047_user_preferences"
down_revision = "0046_document_embeddings"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("user_preferences"):
        fields = {column["name"] for column in inspector.get_columns("user_preferences")}
        if fields != {"username", "custom_instructions", "updated_at"}:
            raise RuntimeError(
                "Existing user_preferences schema is incompatible; restore or reconcile it before upgrading."
            )
        return
    op.create_table(
        "user_preferences",
        sa.Column("username", sa.String(), sa.ForeignKey("users.username"), primary_key=True),
        sa.Column("custom_instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("user_preferences")
