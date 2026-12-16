# syntax=docker/dockerfile:1

FROM python:3.13-alpine@sha256:8f4d8ec8d5b2dfa4e337d6d8daf296a1f71203635ba2a1986873e3f617ec8391 AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.4@sha256:9f130421e930bfbdc563c00740466603f8723158e90297d07957c2294640262b /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --extra redis --extra observability --no-editable

FROM python:3.13-alpine@sha256:8f4d8ec8d5b2dfa4e337d6d8daf296a1f71203635ba2a1986873e3f617ec8391 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/app/.venv/bin:${PATH}" \
    FASTMCP_HOST=0.0.0.0 \
    FASTMCP_PORT=8000

WORKDIR /app

RUN apk add --no-cache sqlite-libs=3.54.1-r1

# The frozen virtualenv contains the runtime; pip and ensurepip are build-only.
RUN /usr/local/bin/python -m pip uninstall -y pip setuptools wheel \
    && /usr/local/bin/python -c "import pathlib, shutil, sysconfig; p=pathlib.Path(sysconfig.get_path('stdlib')) / 'ensurepip'; shutil.rmtree(p)"
RUN addgroup -S -g 10001 app && adduser -S -D -H -u 10001 -G app app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
USER app
EXPOSE 8000
CMD ["python", "-m", "github_unified_mcp.local_server"]
