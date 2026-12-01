"""Add durable finance watchlists, alerts, and alert event history."""

import sqlalchemy as sa
from alembic import op

revision = "0007_finance_watchlists_alerts"
down_revision = "0006_automation_approvals"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "finance_watchlists",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_finance_watchlists_username", "finance_watchlists", ["username"])
    op.create_index("ix_finance_watchlists_project_id", "finance_watchlists", ["project_id"])
    op.create_index("ix_finance_watchlists_created_at", "finance_watchlists", ["created_at"])

    op.create_table(
        "finance_watchlist_items",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "watchlist_id",
            sa.String(),
            sa.ForeignKey("finance_watchlists.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("asset_type", sa.String(), nullable=False, server_default="stock"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "watchlist_id",
            "symbol",
            "asset_type",
            name="uq_finance_watchlist_item_symbol",
        ),
    )
    op.create_index(
        "ix_finance_watchlist_items_watchlist_id",
        "finance_watchlist_items",
        ["watchlist_id"],
    )
    op.create_index("ix_finance_watchlist_items_username", "finance_watchlist_items", ["username"])
    op.create_index("ix_finance_watchlist_items_symbol", "finance_watchlist_items", ["symbol"])
    op.create_index("ix_finance_watchlist_items_asset_type", "finance_watchlist_items", ["asset_type"])
    op.create_index("ix_finance_watchlist_items_created_at", "finance_watchlist_items", ["created_at"])

    op.create_table(
        "finance_alerts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column(
            "watchlist_id",
            sa.String(),
            sa.ForeignKey("finance_watchlists.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("asset_type", sa.String(), nullable=False, server_default="stock"),
        sa.Column("condition", sa.String(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("quote_currency", sa.String(), nullable=True),
        sa.Column("label", sa.String(), nullable=False, server_default=""),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column("check_interval_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("last_value", sa.Float(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(), nullable=True),
        sa.Column("next_check_at", sa.DateTime(), nullable=True),
        sa.Column("triggered_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    for column in (
        "username",
        "watchlist_id",
        "symbol",
        "asset_type",
        "enabled",
        "status",
        "next_check_at",
        "created_at",
    ):
        op.create_index(f"ix_finance_alerts_{column}", "finance_alerts", [column])

    op.create_table(
        "finance_alert_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "alert_id",
            sa.String(),
            sa.ForeignKey("finance_alerts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("observed_value", sa.Float(), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("source_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    for column in ("alert_id", "username", "event_type", "created_at"):
        op.create_index(
            f"ix_finance_alert_events_{column}",
            "finance_alert_events",
            [column],
        )


def downgrade():
    for column in ("created_at", "event_type", "username", "alert_id"):
        op.drop_index(f"ix_finance_alert_events_{column}", table_name="finance_alert_events")
    op.drop_table("finance_alert_events")

    for column in (
        "created_at",
        "next_check_at",
        "status",
        "enabled",
        "asset_type",
        "symbol",
        "watchlist_id",
        "username",
    ):
        op.drop_index(f"ix_finance_alerts_{column}", table_name="finance_alerts")
    op.drop_table("finance_alerts")

    op.drop_index("ix_finance_watchlist_items_created_at", table_name="finance_watchlist_items")
    op.drop_index("ix_finance_watchlist_items_asset_type", table_name="finance_watchlist_items")
    op.drop_index("ix_finance_watchlist_items_symbol", table_name="finance_watchlist_items")
    op.drop_index("ix_finance_watchlist_items_username", table_name="finance_watchlist_items")
    op.drop_index("ix_finance_watchlist_items_watchlist_id", table_name="finance_watchlist_items")
    op.drop_table("finance_watchlist_items")

    op.drop_index("ix_finance_watchlists_created_at", table_name="finance_watchlists")
    op.drop_index("ix_finance_watchlists_project_id", table_name="finance_watchlists")
    op.drop_index("ix_finance_watchlists_username", table_name="finance_watchlists")
    op.drop_table("finance_watchlists")
