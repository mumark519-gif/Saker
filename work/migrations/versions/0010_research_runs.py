"""Durable research runs with auditable evidence and reports."""

import sqlalchemy as sa
from alembic import op

revision = "0010_research_runs"
down_revision = "0009_work_and_agent_definitions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "research_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(), nullable=False, server_default="deep"),
        sa.Column("status", sa.String(), nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("search_queries_json", sa.JSON(), nullable=False),
        sa.Column("sources_json", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("contradictions_json", sa.JSON(), nullable=False),
        sa.Column("report_markdown", sa.Text(), nullable=False, server_default=""),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    for column in ("username", "project_id", "status", "created_at"):
        op.create_index(f"ix_research_runs_{column}", "research_runs", [column])


def downgrade():
    op.drop_table("research_runs")
