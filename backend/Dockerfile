# ANSME backend image: slim, non-root, with a container healthcheck.

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first for layer caching.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Unprivileged runtime user (no login shell, no home directory writes needed).
RUN groupadd --system --gid 10001 ansme \
    && useradd --system --uid 10001 --gid ansme --no-create-home --shell /usr/sbin/nologin ansme

COPY --chown=root:root app ./app
COPY --chown=root:root alembic ./alembic
COPY --chown=root:root alembic.ini ./alembic.ini
COPY --chown=root:root migrations ./migrations
COPY --chown=root:root docker-entrypoint.sh ./docker-entrypoint.sh
RUN chmod 0555 ./docker-entrypoint.sh

USER ansme

ENV PORT=8000 \
    ENVIRONMENT=production \
    LOG_JSON=true \
    RUN_MIGRATIONS=true \
    WEB_CONCURRENCY=1

EXPOSE 8000

# Liveness only; /health/ready additionally checks the database.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=4)" || exit 1

ENTRYPOINT ["./docker-entrypoint.sh"]
