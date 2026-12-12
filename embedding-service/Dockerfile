# syntax=docker/dockerfile:1

# --- Builder: resolves the locked dependencies into /opt/venv ---
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.6@sha256:af22a52f5eafef3d78e551599d405c02df61919d18028f0cea8eda93bc9986d0 /uv /bin/uv

# Bytecode is compiled at build time: the runtime user cannot write
# __pycache__ next to the packages, so without it every start recompiles
# torch and transformers in memory.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# --- Runtime: the venv only, no uv, no uv cache ---
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

RUN useradd --create-home --shell /usr/sbin/nologin appuser

COPY --from=builder /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

WORKDIR /app
USER appuser

# Optionally pre-download the default sentence-transformers model into
# the image. Default is `false` so no build ever depends on HuggingFace
# Hub by accident — on shared CI runner IP pools (and parallel builds
# of the docling-studio backend) this is exactly what produced the
# anonymous 429 rate-limit cascade traced in audit 0.6.2 #10.
#
# When false, the model is downloaded on first /embed call and lives
# under ~/.cache/huggingface inside the container — mount that path
# as a volume to persist across image rebuilds.
#
# When true, sentence-transformers fetches the model at build time
# (~90 MB for all-MiniLM-L6-v2). Reserve this for release-publishing
# pipelines that want a self-contained image (none today; this opt-in
# exists so operators publishing their own embedding image can keep
# the historical bake-at-build behaviour).
ARG EMBEDDING_MODEL=all-MiniLM-L6-v2
ARG BAKE_MODEL=false
RUN if [ "$BAKE_MODEL" = "true" ]; then \
        python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('${EMBEDDING_MODEL}')"; \
    fi

COPY main.py .

EXPOSE 8001

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
