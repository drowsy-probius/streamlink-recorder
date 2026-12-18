"""Read the pinned project version without importing or installing Streamlink."""

import tomllib
from pathlib import Path


def declared_version() -> str:
    dependencies = tomllib.loads(Path("pyproject.toml").read_text())["dependency-groups"]["worker"]
    return next(item.removeprefix("streamlink==") for item in dependencies if item.startswith("streamlink=="))


if __name__ == "__main__":
    print(declared_version())
