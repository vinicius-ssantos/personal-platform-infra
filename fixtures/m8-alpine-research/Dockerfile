FROM python:3.11-alpine@sha256:7daf79ce858583aa9d034191ef659bb8389b0a6e0782515dd4e91604360de332 AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.4@sha256:9f130421e930bfbdc563c00740466603f8723158e90297d07957c2294640262b /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src/ src/
RUN uv sync --locked --no-dev --no-editable

FROM python:3.11-alpine@sha256:7daf79ce858583aa9d034191ef659bb8389b0a6e0782515dd4e91604360de332
RUN apk add --no-cache sqlite-libs=3.54.1-r1

RUN addgroup -S -g 10001 app && adduser -S -D -H -u 10001 -G app app
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
# Runtime uses the locked virtualenv; remove unused system build tooling.
RUN /usr/local/bin/python -m pip uninstall -y setuptools wheel pip \
    && /usr/local/bin/python -c "import pathlib, shutil, sysconfig; p=pathlib.Path(sysconfig.get_path('stdlib')) / 'ensurepip'; shutil.rmtree(p)"
ENV PATH="/app/.venv/bin:$PATH"
ENV REPO_RESEARCH_ALLOWED_REPOSITORIES="[]"
ENV REPO_RESEARCH_LOG_FORMAT="json"
USER app
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8081/healthz')" || exit 1
ENTRYPOINT ["repo-research-mcp"]
