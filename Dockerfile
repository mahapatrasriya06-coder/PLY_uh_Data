# ============================================================================
# DataForge — Multi-stage Dockerfile
# Stage 1 (builder): install deps into a venv
# Stage 2 (runtime): slim image, non-root user, healthcheck
# ============================================================================

# ----------------------------- Stage 1: builder ---------------------------
FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# System deps needed to build wheels (pyarrow, scipy)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install project + deps into an isolated venv
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install .

# ---------------------------- Stage 2: runtime ----------------------------
FROM python:3.11-slim AS runtime

LABEL org.opencontainers.image.title="dataforge" \
      org.opencontainers.image.description="Enterprise data pipeline: CSV to Trusted Data Products" \
      org.opencontainers.image.version="1.0.0"

# Non-root user
RUN groupadd --gid 1001 dataforge \
    && useradd --uid 1001 --gid dataforge --create-home dataforge

# Copy venv from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# App code + data (read/write dirs for exports & state)
COPY --chown=dataforge:dataforge src ./src
COPY --chown=dataforge:dataforge domains ./domains
COPY --chown=dataforge:dataforge config ./config
COPY --chown=dataforge:dataforge data/raw/sample.csv ./data/raw/sample.csv
RUN mkdir -p /app/data/raw /app/exports/dashboard /app/exports/frontend /app/exports/reports /app/state \
    && chown -R dataforge:dataforge /app

USER dataforge

# Healthcheck: verify the package imports and CLI responds
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD python -c "import pipeline; from pipeline.core.config import settings; settings.load_pipeline_config()" || exit 1

# Default: show CLI help. Override with e.g. `run data/raw/file.csv --auto`
ENTRYPOINT ["dataforge"]
CMD ["--help"]