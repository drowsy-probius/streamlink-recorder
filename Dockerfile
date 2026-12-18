FROM node:24-slim AS web
WORKDIR /build
RUN npm install --global typescript@7.1.2
COPY web/ ./
RUN tsc --strict --target es2022 --module es2022 --lib es2022,dom,dom.iterable app.ts

FROM python:3.13-slim-trixie

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN sed -i 's/^Components: main$/Components: main non-free/' /etc/apt/sources.list.d/debian.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates ffmpeg curl tzdata vainfo \
      intel-media-va-driver-non-free libmfx-gen1.2 i965-va-driver mesa-va-drivers \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 1000 abc \
 && useradd --uid 1000 --gid 1000 -m abc \
 && install -d -o abc -g abc /data /plugins /config

WORKDIR /app
COPY pyproject.toml uv.lock ./
ENV PATH="/app/.venv/bin:$PATH"
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --locked --no-dev --no-install-project --no-python-downloads \
 && python -m streamlink --version
ARG STREAMLINK_VERSION
LABEL org.opencontainers.image.source="https://github.com/drowsy-probius/streamlink-recorder" \
      org.opencontainers.image.description="Live stream recorder with FFmpeg and dynamic HTTP headers" \
      org.opencontainers.image.version="${STREAMLINK_VERSION}"

COPY --from=web /build/app.js /build/index.html /build/style.css /app/web/
COPY entrypoint.py /app/
COPY util/ /app/util/
COPY alembic.ini /app/
COPY migrations/ /app/migrations/
RUN chmod -R a+rX /app/migrations
USER 1000:1000
WORKDIR /data
VOLUME ["/data", "/plugins", "/config"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
 CMD ["python", "-c", "import os,urllib.request;urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:'+os.getenv('PORT','8080')+'/healthz',timeout=3)"]
ENTRYPOINT ["python", "/app/entrypoint.py"]
