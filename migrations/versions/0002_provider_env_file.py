"""Store the path to each provider's dotenv file."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.add_column("providers", sa.Column("env_file", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("providers", "env_file")
