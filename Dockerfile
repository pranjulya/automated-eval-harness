# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:0.11.31 AS uv
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

COPY --from=uv /uv /uvx /bin/

WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev

# Suites, run configs, schemas, fixtures and gate policy: `serve` and `run` read them at runtime.
COPY evaluation ./evaluation

# Artifacts (runs, baselines) live on a volume the non-root user can write.
ENV EVAL_HARNESS_ARTIFACT_ROOT=/data/artifacts
RUN useradd --create-home --uid 10001 harness \
    && mkdir -p /data/artifacts \
    && chown -R harness /data
VOLUME /data
USER harness

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/live', timeout=2)"

# Default: the HTTP API on the deterministic fake target. Requires EVAL_HARNESS_JWT_SECRET (>= 32
# bytes). `docker run --rm eval-harness:dev --version` and any other CLI command still work because
# the entrypoint is the CLI itself.
ENTRYPOINT ["eval-harness"]
CMD ["serve", "--config", "evaluation/configs/fake.json", "--host", "0.0.0.0", "--port", "8080"]
