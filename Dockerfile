FROM python:3.13-slim-trixie AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:$PATH"
RUN groupadd --gid 1000 abc && useradd --uid 1000 --gid 1000 -m abc \
 && install -d -o abc -g abc /data /plugins /config
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY alembic.ini ./
COPY migrations/ migrations/
COPY util/__init__.py util/migrate.py util/models.py util/store.py util/providers.py util/presets.py util/
RUN chmod -R a+rX migrations
LABEL org.opencontainers.image.source="https://github.com/drowsy-probius/streamlink-recorder"

# dashboard
FROM node:24-slim AS web
WORKDIR /build
RUN npm install --global typescript@7.1.2
COPY web/ ./
RUN tsc --strict --target es2022 --module es2022 --lib es2022,dom,dom.iterable app.ts

FROM base AS dashboard
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl tzdata \
 && rm -rf /var/lib/apt/lists/*
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --locked --no-default-groups --group dashboard --no-install-project --no-python-downloads
COPY --from=web /build/app.js /build/index.html /build/style.css /app/web/
COPY util/icons.py util/proxy.py util/
COPY entrypoint.py ./
USER 1000:1000
WORKDIR /data
VOLUME ["/config"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
 CMD ["python", "-c", "import os,urllib.request;urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:'+os.getenv('PORT','8080')+'/healthz',timeout=3)"]
ENTRYPOINT ["python", "/app/entrypoint.py"]

# worker
FROM base AS worker
RUN sed -i 's/^Components: main$/Components: main non-free/' /etc/apt/sources.list.d/debian.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates ffmpeg curl tzdata vainfo \
      intel-media-va-driver-non-free libmfx-gen1.2 i965-va-driver mesa-va-drivers \
 && rm -rf /var/lib/apt/lists/*
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --locked --no-default-groups --group worker --no-install-project --no-python-downloads \
 && python -m streamlink --version
ARG STREAMLINK_VERSION
LABEL org.opencontainers.image.version="${STREAMLINK_VERSION}"
COPY util/common.py util/convert.py util/recorder.py util/stream.py util/stream_worker.py util/
COPY worker.py ./
USER 1000:1000
WORKDIR /data
VOLUME ["/data", "/plugins", "/config"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
 CMD ["python", "-c", "import os,sqlite3,sys;sys.exit(not sqlite3.connect(os.getenv('DB_PATH','/config/recorder.sqlite3')).execute('SELECT 1 FROM worker_status WHERE updated>=unixepoch()-12').fetchone())"]
ENTRYPOINT ["python", "/app/worker.py"]
