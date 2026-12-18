"""Share worker heartbeat and job metrics with the independent dashboard."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.create_table(
        "worker_status",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("updated", sa.Integer(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("statuses", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("worker_status")
