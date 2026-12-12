# syntax=docker/dockerfile:1
# =============================================================================
# Docling Studio — single-image build (frontend + backend, multi-target)
#
# Usage:
#   docker build --target remote -t docling-studio:remote .
#   docker build --target local  -t docling-studio:local  .
#
# Layer order: system packages, then Python dependencies (and models for
# `local`), then the application code and the frontend bundle last. A code
# change only rebuilds the last few MB; the dependency and model layers stay
# cached, and users pulling a new release only download what changed.
# APP_VERSION is declared in the last step of each target for the same reason.
# =============================================================================

# --- Frontend bundle ---
FROM node:22-alpine@sha256:2dcba0c1231f6aeb65339ab6c76a46f4c1e5f697de5a48243abdcbf50edbc498 AS frontend-build

WORKDIR /build
COPY frontend/package*.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ .
ARG APP_VERSION=dev
RUN VITE_APP_VERSION=${APP_VERSION} npm run build

# --- Python dependencies, built into /opt/venv (uv stays in these stages) ---
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS deps-remote

COPY --from=ghcr.io/astral-sh/uv:0.13.6@sha256:af22a52f5eafef3d78e551599d405c02df61919d18028f0cea8eda93bc9986d0 /uv /bin/uv

# Bytecode is compiled at build time: the runtime user cannot write
# __pycache__ next to the packages, so without it every start recompiles
# every imported module in memory.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /build
COPY document-parser/pyproject.toml document-parser/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

FROM deps-remote AS deps-local

# Opt in to the R&D reasoning stack (docling-agent + mellea + their
# transitive LLM SDK weight). Off by default — `/api/reasoning` 503s
# gracefully when the deps aren't present (see infra/docling_agent_reasoning.py).
ARG WITH_REASONING=false

# torch + torchvision come from the PyTorch CPU index via the
# [tool.uv.sources] section of document-parser/pyproject.toml — no
# separate --index-url step. `uv sync --group local` resolves them
# straight to the +cpu builds locked in uv.lock. The reasoning group
# is only pulled in when WITH_REASONING=true.
#
# rapidocr writes into its models directory at runtime: it is handed to
# UID 1000, the `appuser` created in runtime-base. Done in this same step
# so the files are not copied into a second layer.
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$WITH_REASONING" = "true" ]; then \
        uv sync --frozen --no-dev --group local --group reasoning; \
    else \
        uv sync --frozen --no-dev --group local; \
    fi \
    && chown -R 1000:1000 /opt/venv/lib/python3.12/site-packages/rapidocr/models

# --- Runtime base shared by both targets (Python + Nginx, no uv) ---
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS runtime-base

# System deps: poppler (pdf2image), nginx, gettext-base (envsubst for nginx template)
RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    nginx \
    gettext-base \
    && rm -rf /var/lib/apt/lists/*

# Non-root user (UID 1000, relied on by deps-local). nginx runs as this
# user too: no `user` directive, pid file in /tmp, and the directories it
# writes to handed over. The site config is generated at start by
# docker-entrypoint.sh, so the packaged default site is removed.
RUN useradd --uid 1000 --create-home --shell /bin/bash appuser \
    && mkdir -p /app/uploads /app/data \
    && chown -R appuser:appuser /app \
    && sed -i -e '/^user /d' -e 's#^pid .*#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf \
    && rm -f /etc/nginx/sites-enabled/default \
    && chown -R appuser:appuser /etc/nginx/sites-enabled /var/lib/nginx /var/log/nginx

# Nginx config (template stored outside sites-enabled to avoid nginx loading it raw)
COPY nginx.conf.template /etc/nginx/default.template
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

ENV PATH=/opt/venv/bin:$PATH \
    UPLOAD_DIR=/app/uploads \
    DB_PATH=/app/data/docling_studio.db \
    NGINX_MAX_BODY_SIZE=200M

WORKDIR /app
EXPOSE 3000

# Through nginx, so a dead nginx or a dead backend both show as unhealthy.
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --start-interval=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/api/health', timeout=4)"]

CMD ["docker-entrypoint.sh"]

# --- Remote: lightweight, delegates to Docling Serve ---
FROM runtime-base AS remote

COPY --from=deps-remote /opt/venv /opt/venv
COPY --chown=appuser:appuser document-parser/ /app/
COPY --from=frontend-build /build/dist /usr/share/nginx/html

USER appuser
ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION} \
    CONVERSION_ENGINE=remote

# --- Local: full Docling in-process ---
FROM runtime-base AS local

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=deps-local /opt/venv /opt/venv

USER appuser

# Pre-fetch the Docling model checkpoints into the image so the very
# first /api/convert is instant (no inline HuggingFace download with
# the user staring at a spinner). Costs ~+1.3 GB on the image AND
# requires HuggingFace Hub connectivity at build time — on shared CI
# runner IP pools this hits anonymous 429 rate limits.
#
# Default is `false` so no build ever depends on HuggingFace Hub by
# accident. `release.yml` flips this to `true` only when publishing
# the `latest-local` end-user image (single sanctioned HF touch point
# for the project — see docs/architecture/huggingface-dependency-map.md).
# When false, docling downloads on first /api/convert; mount
# /home/appuser/.cache/docling as a volume to persist between restarts.
ARG BAKE_MODELS=false
RUN if [ "$BAKE_MODELS" = "true" ]; then \
        mkdir -p /home/appuser/.cache/docling \
        && docling-tools models download \
             --output-dir /home/appuser/.cache/docling/models --quiet; \
    fi

COPY --chown=appuser:appuser document-parser/ /app/
COPY --from=frontend-build /build/dist /usr/share/nginx/html

ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION} \
    CONVERSION_ENGINE=local
