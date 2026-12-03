"""Privileged migration entry point. Autogeneration and offline SQL are disabled."""

import os

import psycopg
from alembic import context
from sqlalchemy import create_engine

if getattr(context.config.cmd_opts, "autogenerate", False):
    raise RuntimeError("Autogeneration is forbidden; write reviewed versioned SQL")
if context.is_offline_mode():
    raise RuntimeError("Offline migration is not supported")

migration_dsn = (
    context.config.attributes.get("migration_dsn") or os.environ["MARATHON_MIGRATION_DSN"]
).replace("postgresql+psycopg://", "postgresql://", 1)
engine = create_engine(
    "postgresql+psycopg://",
    hide_parameters=True,
    creator=lambda: psycopg.connect(migration_dsn),
)

with engine.connect() as connection:
    if context.config.attributes.get("temporary_initializer"):
        if connection.exec_driver_sql("SELECT session_user,current_user").one() != (
            "marathon_initializer",
            "marathon_initializer",
        ):
            raise RuntimeError("Unsafe temporary migration principal")
        connection.exec_driver_sql("SET createrole_self_grant = 'set, inherit'")
        connection.commit()
    context.configure(
        connection=connection,
        target_metadata=None,
        version_table_schema="public",
        compare_type=False,
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
