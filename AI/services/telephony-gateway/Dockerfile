# syntax=docker/dockerfile:1
#
# Build context is AI/services/telephony-gateway/ itself (no workspace/
# local-path dependencies, unlike Backend/api) — build with:
#   docker build -t intelzo-telephony-gateway AI/services/telephony-gateway
# Mirrors AI/agent/Dockerfile's conventions (uv base image, multi-stage,
# non-root final user).

ARG PYTHON_VERSION=3.13
FROM ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-bookworm-slim AS base

ENV PYTHONUNBUFFERED=1
ENV UV_COMPILE_BYTECODE=1

# --- Build stage -----------------------------------------------------------
FROM base AS build
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN mkdir -p src
RUN uv sync --locked
COPY . .

# --- Production stage -------------------------------------------------------
FROM base
ARG UID=10001
RUN groupadd --gid "${UID}" appuser \
  && useradd --uid "${UID}" --gid appuser --home-dir /app --shell /sbin/nologin appuser

COPY --from=build --chown=appuser:appuser /app /app
WORKDIR /app
USER appuser

EXPOSE 8100
CMD ["uv", "run", "uvicorn", "telephony_gateway.main:app", "--host", "0.0.0.0", "--port", "8100"]
