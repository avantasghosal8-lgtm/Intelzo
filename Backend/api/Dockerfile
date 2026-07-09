# syntax=docker/dockerfile:1
#
# Build context MUST be the REPO ROOT, not Backend/api/ — this service's
# pyproject.toml declares editable path dependencies on two sibling
# packages (packages/schemas, packages/flow-engine), which have to be
# inside the Docker build context to be copied in at all. Build with:
#
#   docker build -f Backend/api/Dockerfile -t intelzo-backend-api .
#
# run from the repo root (see infra/terraform/README.md's deploy section).
# Mirrors AI/agent/Dockerfile's conventions (uv base image, multi-stage,
# non-root final user).

ARG PYTHON_VERSION=3.13
FROM ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-bookworm-slim AS base

ENV PYTHONUNBUFFERED=1
ENV UV_COMPILE_BYTECODE=1

# --- Build stage -----------------------------------------------------------
FROM base AS build

RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    python3-dev \
  && rm -rf /var/lib/apt/lists/*

# Mirrors the repo's own relative directory structure (Backend/api's
# pyproject.toml points at "../../packages/schemas" via [tool.uv.sources])
# so uv's editable install resolves correctly both at build time and at
# runtime in the final stage below — renaming/flattening these paths would
# silently break the editable-install path references baked into the venv.
WORKDIR /build
COPY packages/schemas packages/schemas
COPY packages/flow-engine packages/flow-engine
COPY Backend/api Backend/api

WORKDIR /build/Backend/api
RUN uv sync --locked

# --- Production stage -------------------------------------------------------
FROM base

ARG UID=10001
RUN groupadd --gid "${UID}" appuser \
  && useradd --uid "${UID}" --gid appuser --home-dir /build --shell /sbin/nologin appuser

# Whole /build tree, not just Backend/api/ — see the build stage's comment
# on why the editable-install path structure has to stay intact.
COPY --from=build --chown=appuser:appuser /build /build

WORKDIR /build/Backend/api
USER appuser

EXPOSE 8000
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
