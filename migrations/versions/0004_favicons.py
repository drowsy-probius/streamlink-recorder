"""Cache domain icons separately from recording jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.create_table(
        "favicons",
        sa.Column("domain", sa.Text(), primary_key=True),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("mime", sa.Text(), nullable=False),
        sa.Column("expires", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("favicons")
