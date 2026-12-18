"""Run all pending Alembic revisions before the service opens SQLite."""

from pathlib import Path

from alembic import command
from alembic.config import Config


def upgrade(path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    config = Config(root / "alembic.ini")
    config.set_main_option("script_location", str(root / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{path.as_posix()}")
    command.upgrade(config, "head")
