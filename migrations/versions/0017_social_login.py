"""Add durable social identities and replay-safe OAuth login state."""

import sqlalchemy as sa
from alembic import op

revision = "0017_social_login"
down_revision = "0016_interactive_browser"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "social_identities",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), sa.ForeignKey("users.username", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("last_login_at", sa.DateTime()),
        sa.UniqueConstraint("provider", "subject", name="uq_social_provider_subject"),
    )
    op.create_index("ix_social_identities_username", "social_identities", ["username"])
    op.create_index("ix_social_identities_provider", "social_identities", ["provider"])
    op.create_table(
        "oauth_login_states",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("state_hash", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("verifier_encrypted", sa.Text(), nullable=False),
        sa.Column("return_to", sa.String(), nullable=False, server_default="/"),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_index("ix_oauth_login_states_state_hash", "oauth_login_states", ["state_hash"], unique=True)
    op.create_index("ix_oauth_login_states_provider", "oauth_login_states", ["provider"])
    op.create_index("ix_oauth_login_states_expires_at", "oauth_login_states", ["expires_at"])


def downgrade():
    op.drop_table("oauth_login_states")
    op.drop_table("social_identities")
