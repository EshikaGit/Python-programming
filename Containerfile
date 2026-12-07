# Minimal image: uv (python 3.12) + make. Dependencies come from the committed uv.lock.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends make ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Keep the virtualenv out of the bind-mounted project so a host .venv (macOS/Windows) can't clash.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /work
