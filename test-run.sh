#!/usr/bin/env bash
set -euo pipefail
image=${1:-ghcr.io/drowsy-probius/streamlink-recorder:latest}
cid=$(docker run -d --network none "$image")
trap 'docker rm -fv "$cid" >/dev/null' EXIT
for _ in {1..20}; do
  if docker exec "$cid" curl -fsS http://127.0.0.1:8080/healthz 2>/dev/null; then break; fi
  sleep 1
done
docker exec "$cid" curl -fsS http://127.0.0.1:8080/healthz
docker exec "$cid" curl -fsS http://127.0.0.1:8080/assets/app.js -o /dev/null
docker exec "$cid" python -m streamlink --version
docker exec "$cid" ffmpeg -v error -f lavfi -i testsrc2=size=160x96:rate=10 -frames:v 10 -c:v libx264 -f null -
docker restart -t 25 "$cid" >/dev/null
docker exec "$cid" curl --retry 8 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:8080/api/state -o /dev/null
