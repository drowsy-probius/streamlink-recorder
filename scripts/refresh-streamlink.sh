#!/usr/bin/env bash
# Resolve a compatible stable release in this checkout. Only CI commits it after a successful push.
set -euo pipefail
current=$(python3 "$(dirname "$0")/version.py")
uv lock --check
uv add --group worker --no-sync --upgrade-package streamlink "streamlink>=$current"
version=$(uv run --locked --no-dev python -c 'from importlib.metadata import version; print(version("streamlink"))')
uv add --group worker --no-sync "streamlink==$version"
uv sync --locked
uv lock --check
test "$(uv run --locked python -c 'from importlib.metadata import version; print(version("streamlink"))')" = "$version"
