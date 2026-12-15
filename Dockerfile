# syntax=docker/dockerfile:1
# check=skip=InvalidDefaultArgInFrom
# Multi-stage build (design D9): uv builds the venv, a slim runtime runs it as non-root.

# Versions come from mise.toml through the docker:* mise tasks, so the image runs
# the same Python that CI tests. No defaults (hence the check skip above): a plain
# `docker build` without them fails fast.
ARG PYTHON_VERSION
ARG UV_VERSION

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# --- builder ------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# Dependencies first, so this layer is cached until uv.lock changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# --- runtime ------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS runtime

ARG VERSION=0.0.0-dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="umai-mcp" \
      org.opencontainers.image.description="MCP server to search restaurants on tabelog.com" \
      org.opencontainers.image.source="https://github.com/erost/umai-mcp" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

# tini runs as PID 1 and forwards signals. Without it the server is PID 1, where the
# kernel ignores signals that have no handler, and `docker stop` on the stdio
# transport waits for SIGKILL.
# /data holds the location catalogue (UMAI_MCP_DATA_DIR). No VOLUME instruction, so
# no anonymous volumes pile up: mount a named volume there to keep it across
# container re-creation (compose.yaml does).
RUN apt-get update \
 && apt-get install --yes --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && install --directory --owner app --group app /data

COPY --from=builder --chown=app:app /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    UMAI_MCP_TRANSPORT=streamable-http \
    UMAI_MCP_HOST=0.0.0.0 \
    UMAI_MCP_PORT=8000 \
    UMAI_MCP_DATA_DIR=/data

USER app
EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "--", "umai-mcp"]
