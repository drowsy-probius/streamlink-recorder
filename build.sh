#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
image=${IMAGE:-ghcr.io/drowsy-probius/streamlink-recorder}
version=$(uv run --locked python -c 'from importlib.metadata import version; print(version("streamlink"))')
docker build --build-arg STREAMLINK_VERSION="$version" \
  --label org.opencontainers.image.revision="$(git rev-parse HEAD)" \
  -t "$image:latest" -t "$image:streamlink-$version" .
