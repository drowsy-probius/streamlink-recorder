#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
image=${IMAGE:-ghcr.io/drowsy-probius/streamlink-recorder}
if (( !$# )); then set -- dashboard worker; fi
for role in "$@"; do
  [[ "$role" == dashboard || "$role" == worker ]] || exit 2
  docker build --pull --target "$role" --build-arg STREAMLINK_VERSION="$(python3 scripts/version.py)" \
    --label org.opencontainers.image.revision="$(git rev-parse HEAD)" -t "$image:$role" .
done
