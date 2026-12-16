# Builder resolves nothing: it installs exactly what uv.lock pins, so the image
# ships the dependency set CI tested rather than whatever the ranges resolve to
# on build day.
FROM python:3.12-alpine@sha256:8c37df459620ab644e3142a181e01740087b8ad1b0fe52b82529949098fb8e10 AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.4@sha256:9f130421e930bfbdc563c00740466603f8723158e90297d07957c2294640262b /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, in their own layer: they only change when the lock does.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project --extra redis

COPY src ./src
RUN uv sync --frozen --no-dev --no-editable --extra redis


FROM python:3.12-alpine@sha256:8c37df459620ab644e3142a181e01740087b8ad1b0fe52b82529949098fb8e10 AS runtime

LABEL org.opencontainers.image.source="https://github.com/vinicius-ssantos/central-mcp-gateway" \
      org.opencontainers.image.description="Central MCP gateway for the personal platform" \
      org.opencontainers.image.licenses="UNLICENSED"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Isolated Alpine compatibility experiment: no production publication.
RUN apk add --no-cache sqlite-libs=3.54.1-r1

RUN /usr/local/bin/python -m pip uninstall -y pip setuptools wheel \
    && /usr/local/bin/python -c "import pathlib, shutil, sysconfig; p=pathlib.Path(sysconfig.get_path('stdlib')) / 'ensurepip'; shutil.rmtree(p)" \
    && addgroup -S -g 10001 gateway && adduser -S -D -H -u 10001 -G gateway gateway

COPY --from=builder --chown=gateway:gateway /app/.venv /app/.venv

USER gateway
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"

CMD ["central-mcp-gateway"]
