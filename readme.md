# Streamlink Recorder

[한국어 사용 설명서](readme.ko.md) · [Image workflow](.github/workflows/image.yml)

Run multiple independent Streamlink recording jobs in one Linux container. The Korean dashboard manages jobs, header providers, live recording progress and an FFmpeg conversion queue. SQLite persists configuration and pending conversions.

## Run

```bash
mkdir -p config data providers
docker run -d --name recorder --restart unless-stopped --stop-timeout 35 \
  -p 127.0.0.1:8080:8080 \
  -v "$PWD/config:/config" -v "$PWD/data:/data" \
  -v "$PWD/providers:/providers:ro" \
  ghcr.io/drowsy-probius/streamlink-recorder:latest
```

The container runs as UID/GID 1000 and listens on `0.0.0.0:8080`. Give that user write access to the config and data directories. If the package is private, sign in with `docker login ghcr.io` and a token with package read access. Use the command above for this release. The existing Compose file targets the previous single-channel image.

**There is no dashboard or API authentication.** Keep access limited to trusted operators. Anyone with access can edit jobs and direct provider headers to arbitrary URLs. Avoid secrets in job names and URLs. Open [the dashboard](http://127.0.0.1:8080) and add a job. Active jobs reconnect after edits.

## Dynamic authentication

Mount trusted Python, Bash or executable files in `/providers`. Register a script by name in the dashboard and assign it to a job. Return a JSON object mapping HTTP header names to strings on stdout. Tests show header names only. Scripts run on each probe and before recording or reconnecting. Active streams continue with their existing connection.

The [OpenBao provider](examples/openbao_headers.py) reads the latest `chzzk_cookie` string as a Cookie header. Set `BAO_ADDR`, `BAO_KV_PATH` and mount a read-only token at `/run/secrets/bao_token`. Defaults are KV v2, mount `secret`, and a 12-second script timeout. See the Korean guide for overrides. A separate service renews the upstream cookie.

## Storage and encoding

Each completed TS segment becomes a sibling MP4. By default the app deletes the TS **only after successful conversion and duration and track checks**. Select **원본 TS 보존** to retain the original. Conversion failures and name collisions preserve the original. Remuxing saves CPU but generally does little to reduce file size.

For VA-API or Intel QSV pass `--device /dev/dri:/dev/dri --group-add "$(stat -c %g /dev/dri/renderD128)"`. Select the encoder in the job editor. The default is software H.264. NVIDIA NVENC needs the NVIDIA Container Toolkit and the video driver capability.

## Development

Python 3.13 dependencies are pinned in `uv.lock`. Install FFmpeg and ffprobe for integration tests.

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
./build.sh
./test-run.sh
```

The GitHub workflow checks Streamlink on Sundays at 19:17 UTC and on main pushes. Automatic runs skip Docker when the declared version is current. Manual dispatch forces a build. After a successful update it pushes the tested image tags to GHCR, then commits the project pin and lockfile. Deployments remain manual.

### Retention

The upstream repository uses seven-day Actions artifact and log retention. The workflow disables the setup-uv remote cache and does not upload intermediate build artifacts. Successful main runs keep the three newest unexpired repository artifacts and the latest GHCR image plus two earlier automated builds. Custom tags and untagged manifests are protected. Without a unique latest tag no images are deleted.

Run **python3 scripts/retention.py** with an authenticated GitHub CLI to preview eligible items without deleting anything.
