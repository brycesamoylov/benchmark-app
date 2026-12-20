ARG PYTHON_IMAGE=docker.io/library/python:3.13-slim-bookworm
ARG NODE_IMAGE=docker.io/library/node:24-bookworm-slim

FROM ${PYTHON_IMAGE} AS source
WORKDIR /source
COPY . .
RUN python scripts/validate_container_source.py --root /source

FROM ${NODE_IMAGE} AS dashboard
ARG PNPM_VERSION=11.28.6
ENV NEXT_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1
WORKDIR /frontend
RUN npm install --global pnpm@${PNPM_VERSION}
COPY --from=source /source/apps/dashboard/package.json /source/apps/dashboard/pnpm-lock.yaml /source/apps/dashboard/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY --from=source /source/apps/dashboard/ ./
RUN pnpm run build

FROM ${PYTHON_IMAGE} AS builder
ARG UV_VERSION=0.13.1
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
WORKDIR /app
RUN pip install --no-cache-dir uv==${UV_VERSION}
COPY --from=source /source/pyproject.toml /source/uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev
COPY --from=source /source/apps/api ./apps/api
COPY --from=source /source/packages ./packages
COPY --from=source /source/database ./database
COPY --from=source /source/examples/synthetic ./examples/synthetic
COPY --from=source /source/docker/entrypoint.sh ./docker/entrypoint.sh
RUN uv sync --frozen --no-dev

FROM ${PYTHON_IMAGE} AS runtime
WORKDIR /app
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin benchmark \
    && mkdir -p /var/lib/benchmark/config /var/lib/benchmark/data /var/lib/benchmark/state /var/lib/benchmark/cache \
    && chown -R benchmark:benchmark /var/lib/benchmark
COPY --from=builder --chown=benchmark:benchmark /app /app
COPY --from=dashboard --chown=benchmark:benchmark /frontend/out /app/apps/dashboard/out
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    BENCHMARK_RUNTIME_DIR=/var/lib/benchmark \
    BENCHMARK_CONFIG_DIR=/var/lib/benchmark/config \
    BENCHMARK_DATA_DIR=/var/lib/benchmark/data \
    BENCHMARK_STATE_DIR=/var/lib/benchmark/state \
    BENCHMARK_CACHE_DIR=/var/lib/benchmark/cache \
    BENCHMARK_SETTINGS_FILE=/var/lib/benchmark/config/settings.env \
    DASHBOARD_DATABASE_PATH=/var/lib/benchmark/data/benchmark.sqlite \
    DASHBOARD_STATIC_PATH=/app/apps/dashboard/out \
    DATABASE_URL=sqlite+pysqlite:///:memory: \
    BENCHMARK_BIND_HOST=0.0.0.0 PORT=8000 \
    APP_ENV=development LOCAL_ADMIN_ENABLED=true SETUP_ALLOW_OPERATIONAL=false \
    BENCHMARK_DEMO=false NEXT_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1
USER 10001:10001
VOLUME ["/var/lib/benchmark"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-m", "packages.container_runtime", "health"]
ENTRYPOINT ["bash", "docker/entrypoint.sh"]
CMD ["serve"]
