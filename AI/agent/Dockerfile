# syntax=docker/dockerfile:1
#
# Build context MUST be the REPO ROOT, not AI/agent/ — this service's
# pyproject.toml declares editable path dependencies on two sibling
# packages (packages/schemas via "../../packages/schemas", AI/providers via
# "../providers"), which have to be inside the Docker build context to be
# copied in at all (see Backend/api/Dockerfile for the same pattern). Build
# with, from the repo root:
#
#   docker build -f AI/agent/Dockerfile -t intelzo-agent .
#
# Phase 6 found this Dockerfile previously failed to build at all —
# `uv sync --locked` errored on "path could not be normalized:
# /app/../../packages/schemas" — because it was being built with AI/agent/
# as its own context (see this file's git history), which can't reach
# outside itself to copy those sibling packages in. Fixed by mirroring the
# repo's own relative directory layout inside the image instead (same fix
# as Backend/api/Dockerfile), not by rewriting the path dependencies.

# Use the official UV Python base image with Python 3.14 on Debian Bookworm
# UV is a fast Python package manager that provides better performance than pip
# We use the slim variant to keep the image size smaller while still having essential tools
ARG PYTHON_VERSION=3.14
FROM ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-bookworm-slim AS base

# Keeps Python from buffering stdout and stderr to avoid situations where
# the application crashes without emitting any logs due to buffering.
ENV PYTHONUNBUFFERED=1

# Compile Python source to bytecode (.pyc) during install so the first import
# doesn't pay the compilation cost. This reduces agent cold-start time at the
# expense of a slightly longer build.
ENV UV_COMPILE_BYTECODE=1

# Ensure local models are downloaded to a shared directory accessible by all stages.
ENV HF_HOME=/build/AI/agent/.cache/huggingface
ENV TORCH_HOME=/build/AI/agent/.cache/torch

# --- Build stage ---
# Install dependencies, build native extensions, and prepare the application
FROM base AS build

# Install build dependencies required for Python packages with native extensions
# gcc: C compiler needed for building Python packages with C extensions
# g++: C++ compiler needed for building Python packages with C++ extensions
# python3-dev: Python development headers needed for compilation
# We clean up the apt cache after installation to keep the image size down
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    python3-dev \
  && rm -rf /var/lib/apt/lists/*

# Mirrors the repo's own relative directory structure (this package's
# pyproject.toml points at "../../packages/schemas" and "../providers" via
# [tool.uv.sources]) so uv's editable install resolves correctly both at
# build time and at runtime in the final stage below — flattening these
# paths would silently break the editable-install path references baked
# into the venv (see this file's top-of-file comment).
WORKDIR /build
COPY packages/schemas packages/schemas
COPY AI/providers AI/providers
COPY AI/agent AI/agent

WORKDIR /build/AI/agent

# Install Python dependencies using UV's lock file
# --locked ensures we use exact versions from uv.lock for reproducible builds
# This creates a virtual environment and installs all dependencies
# Ensure your uv.lock file is checked in for consistency across environments
RUN uv sync --locked

# Pre-download any ML models or files the agent needs
# This runs after uv sync so the download layer is cached across code-only
# changes. The module-level command discovers installed livekit-plugins-*
# packages without loading your agent code.
RUN uv run --module livekit.agents download-files

# --- Production stage ---
# Build tools (gcc, g++, python3-dev) are not included in the final image
FROM base

# Create a non-privileged user that the app will run under.
# See https://docs.docker.com/build/building/best-practices/#user
ARG UID=10001
RUN adduser \
    --disabled-password \
    --gecos "" \
    --home "/build" \
    --shell "/sbin/nologin" \
    --uid "${UID}" \
    appuser

# Whole /build tree, not just AI/agent/ — see the build stage's comment on
# why the editable-install path structure has to stay intact.
COPY --from=build --chown=appuser:appuser /build /build

WORKDIR /build/AI/agent

# Switch to the non-privileged user for all subsequent operations
# This improves security by not running as root
USER appuser

# Run the AgentServer using UV
# UV will activate the virtual environment and run the agent.
# The "start" command tells the AgentServer to connect to LiveKit and begin waiting for jobs.
CMD ["uv", "run", "src/agent.py", "start"]
