# Streamlink Recorder

[한국어 설명서](readme.ko.md)

Run one dashboard and one recording worker per local SQLite database. Both mount the same writable /config and need access to header script resources. Only the worker needs /data and GPU devices. Stop the old combined service before switching and keep its original paths. Both services run as UID/GID 1000. The dashboard listens on 0.0.0.0:8080 without authentication. Restrict it to trusted networks.

```bash
mkdir -p config data
docker compose up -d dashboard worker
docker compose pull dashboard
docker compose up -d --no-deps dashboard
```

Use the same update commands with worker when a recording gap is acceptable. Restarting the worker finalizes the current segment, resumes active jobs in new files and requeues interrupted conversions. Update both services together for shared schema changes.

Create Python or Bash header scripts directly in the dashboard. An optional container-side dotenv file is read on each invocation. Move any previous JSON settings into this file before upgrading; the script prints one JSON object containing HTTP header names and values. Secret-store-specific behavior, Docker networks, and hardware devices are not built in. The OpenBao file under `examples/` is only reference code that can be adapted and pasted into the dashboard.

Each job can set an optional HTTP proxy such as `http://proxy1:8888`. It applies only to that job's Streamlink probe and download. Leave it empty for a direct connection.

Completed TS segments are converted beside the source. The default is CPU H.264. A successfully verified MP4 replaces its TS unless **원본 TS 보존** is selected. Hardware devices are optional, user-supplied Docker mappings and job settings.

Leave the device blank to probe compatible render nodes (Arc A380 first) for VA-API/QSV or use FFmpeg's automatic NVIDIA selection for NVENC. An explicit render path or NVIDIA index overrides detection. The HEVC VA-API preset targets 80% of input bitrate with global quality 22 and audio passthrough. The dashboard caches HTTPS /favicon.ico per host in SQLite for seven days, fetched directly without job headers or proxies.

SQLAlchemy models and ordered Alembic revisions manage SQLite. Every container start automatically upgrades the existing database to the latest revision.

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
```

Pushes compare each role's code, build steps and locked dependencies to published GHCR images. Manual dispatch selects dashboard, worker or both. Weekly checks skip current Streamlink pins and commit updated dependencies after publication. Retention keeps three releases per role and three Actions artifacts.
