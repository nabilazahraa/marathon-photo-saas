FROM python:3.13.9-slim-bookworm AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.9.10 /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY apps/api/src ./src
RUN uv sync --locked --no-dev && useradd --uid 10001 --create-home api
COPY certs/rds-global-bundle.pem ./certs/global-bundle.pem
COPY alembic.ini ./release/alembic.ini
COPY db/migrations ./release/db/migrations
COPY docs/database ./release/docs/database
COPY docs/exec-plans/p3-rds-bootstrap-guard-hashes.json ./release/docs/exec-plans/p3-rds-bootstrap-guard-hashes.json
COPY scripts/stage3/migrate_0017.py scripts/stage3/private_migration_task.py scripts/stage3/pipeline_migration.py scripts/stage3/pipeline_migration_task.py ./operators/
USER api
EXPOSE 8000
CMD [".venv/bin/uvicorn", "marathon_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM runtime AS hosted
CMD [".venv/bin/uvicorn", "marathon_api.hosted_runtime:create_hosted_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]

# Preserve the default local Compose image behavior. ECS publishes --target hosted.
FROM runtime AS local
