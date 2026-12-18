# Streamlink Recorder

[한국어 설명서](readme.ko.md)

One Linux container records multiple independent Streamlink jobs. SQLite stores jobs, dashboard-managed header scripts, and the FFmpeg conversion queue.

```bash
mkdir -p config
docker run -d --name recorder --restart unless-stopped --stop-timeout 35 \
  -p 8080:8080 -v "$PWD/config:/config" -v "$PWD/data:/data" \
  ghcr.io/drowsy-probius/streamlink-recorder:latest
```

The container listens on `0.0.0.0:8080` and runs as UID/GID 1000. There is no dashboard authentication.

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

Code pushes and manual dispatch always build. The scheduled run skips the image when the pinned Streamlink version is already current. A successful version update then commits `pyproject.toml` and `uv.lock`; retention jobs limit Actions artifacts and older GHCR images.
