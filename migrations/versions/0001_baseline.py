"""Create the initial recorder schema.

Revision ID: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "providers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("program", sa.Text(), nullable=False, server_default=""),
        sa.Column("language", sa.Text(), nullable=False, server_default="python"),
        sa.Column("script", sa.Text(), nullable=False, server_default=""),
        sa.Column("values_json", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("quality", sa.Text(), nullable=False),
        sa.Column("proxy", sa.Text(), nullable=False, server_default=""),
        sa.Column("provider_id", sa.Integer(), sa.ForeignKey("providers.id"), nullable=True),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("encoder", sa.Text(), nullable=False),
        sa.Column("options", sa.Text(), nullable=False),
        sa.Column("device", sa.Text(), nullable=False, server_default=""),
        sa.Column("keep_ts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "conversions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False, unique=True),
        sa.Column("encoder", sa.Text(), nullable=False),
        sa.Column("options", sa.Text(), nullable=False),
        sa.Column("device", sa.Text(), nullable=False, server_default=""),
        sa.Column("keep_ts", sa.Integer(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="queued"),
        sa.Column("message", sa.Text(), nullable=True, server_default=""),
        sa.Column("progress", sa.Float(), nullable=True, server_default="0"),
        sa.Column("source_size", sa.Integer(), nullable=True, server_default="0"),
        sa.Column("output_size", sa.Integer(), nullable=True, server_default="0"),
        sa.Column("created", sa.Integer(), nullable=False, server_default=sa.text("(unixepoch())")),
    )
    op.create_index("conversion_status", "conversions", ["state", "id"])


def downgrade() -> None:
    op.drop_index("conversion_status", table_name="conversions")
    op.drop_table("conversions")
    op.drop_table("jobs")
    op.drop_table("providers")
