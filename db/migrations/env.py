"""Privileged migration entry point. Autogeneration and offline SQL are disabled."""

import os

import psycopg
from alembic import context
from sqlalchemy import create_engine

if getattr(context.config.cmd_opts, "autogenerate", False):
    raise RuntimeError("Autogeneration is forbidden; write reviewed versioned SQL")
if context.is_offline_mode():
    raise RuntimeError("Offline migration is not supported")

migration_dsn = os.environ["MARATHON_MIGRATION_DSN"].replace(
    "postgresql+psycopg://", "postgresql://", 1
)
engine = create_engine(
    "postgresql+psycopg://",
    hide_parameters=True,
    creator=lambda: psycopg.connect(migration_dsn),
)

with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=None,
        version_table_schema="public",
        compare_type=False,
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
