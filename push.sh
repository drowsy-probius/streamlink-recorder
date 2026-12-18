#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
image=${IMAGE:-ghcr.io/drowsy-probius/streamlink-recorder}
./build.sh
./test-run.sh "$image:latest"
version=$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}' "$image:latest")
docker push "$image:streamlink-$version"
docker push "$image:latest"
