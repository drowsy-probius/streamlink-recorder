#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
image=${IMAGE:-ghcr.io/drowsy-probius/streamlink-recorder}
if (( !$# )); then set -- dashboard worker; fi
./build.sh "$@"
./test-run.sh "$@"
for role in "$@"; do docker push "$image:$role"; done
