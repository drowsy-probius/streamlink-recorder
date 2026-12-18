#!/usr/bin/env bash
set -euo pipefail
image=${IMAGE:-ghcr.io/drowsy-probius/streamlink-recorder}
if (( !$# )); then set -- dashboard worker; fi
cid=
cleanup() {
  if [[ -n "$cid" ]]; then docker rm -fv "$cid" >/dev/null; fi
}
trap cleanup EXIT
for role in "$@"; do
  cid=$(docker run -d --network none "$image:$role")
  for _ in {1..25}; do
    if [[ "$role" == dashboard ]]; then
      if docker exec "$cid" curl -fsS http://127.0.0.1:8080/api/state -o /dev/null 2>/dev/null; then break; fi
    elif docker exec "$cid" python -c 'import sqlite3; assert sqlite3.connect("file:/config/recorder.sqlite3?mode=ro",uri=True).execute("SELECT 1 FROM worker_status").fetchone()' 2>/dev/null; then break
    fi
    sleep 1
  done
  if [[ "$role" == dashboard ]]; then
    docker exec "$cid" curl -fsS http://127.0.0.1:8080/healthz
    docker exec "$cid" curl -fsS http://127.0.0.1:8080/assets/app.js -o /dev/null
    docker exec "$cid" curl -fsS http://127.0.0.1:8080/api/state -o /dev/null
  else
    docker exec "$cid" python -c 'import sqlite3; assert sqlite3.connect("/config/recorder.sqlite3").execute("SELECT 1 FROM worker_status").fetchone()'
    docker exec "$cid" python -m streamlink --version
    docker exec "$cid" ffmpeg -v error -f lavfi -i testsrc2=size=160x96:rate=10 -frames:v 10 -c:v libx264 -f null -
  fi
  docker stop -t 25 "$cid" >/dev/null
  cleanup
  cid=
done
