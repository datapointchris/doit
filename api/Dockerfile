# doit's service. Built from the repository root, because the service runs the
# root package's view code and its pins are the workspace's lock there.
# Dockerfile.dockerignore beside this file keeps everything else out of the context.

FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim AS build

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0

# The root package takes its version from git, and the context carries no
# .git. The release passes the version it built from.
ARG DOIT_VERSION=0.0.0
ENV UV_DYNAMIC_VERSIONING_BYPASS=${DOIT_VERSION}

WORKDIR /app

# Dependencies first, in their own layer, so a source change does not reinstall
# them. uv loads the workspace from the root pyproject and api/'s.
COPY pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=api/pyproject.toml,target=api/pyproject.toml \
    uv sync --locked --package doit-api --no-install-workspace --no-dev

COPY README.md LICENSE ./
COPY src/ src/
COPY uv.lock ./
COPY api/pyproject.toml api/
COPY api/src/ api/src/
# The cache mount outlives a build, and uv takes the root package's wheel from
# it while pyproject.toml is unchanged, whatever src/ holds. Refreshing the
# package builds its wheel from the src/ copied above.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --package doit-api --no-dev --no-editable --refresh-package doit

FROM python:3.13-slim-trixie

# The base tag's packages trail trixie-security until the tag is rebuilt, so
# the upgrade takes each published security fix when the image is built. The
# service runs from /app/.venv, which uv builds, so the base image's own pip is
# removed: nothing here runs it, and it vendors libraries of its own.
RUN apt-get update && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall --yes pip

# The database lives on a volume mounted at /var/lib/doit-api, writable by this
# uid, so the image and the volume agree on who may write it.
RUN groupadd --system --gid 10024 doit && useradd --system --uid 10024 --gid doit --no-create-home doit \
    && mkdir -p /var/lib/doit-api && chown doit:doit /var/lib/doit-api

COPY --from=build --chown=doit:doit /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 DOIT_API_DATABASE=/var/lib/doit-api/doit.db

USER 10024:10024

EXPOSE 8080

# /health answers with no auth and no dependency, so a failing probe means the
# process itself is wedged.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2).status == 200 else 1)"]

CMD ["doit-api"]
