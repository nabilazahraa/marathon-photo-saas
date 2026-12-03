"""Initializer compatibility on a separate PostgreSQL 17 database and CREATEROLE operator.

Requires an explicitly supplied disposable database. Never uses development DSNs.
"""

import os
import runpy
import secrets
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import URL

from marathon_api.database import Database, WorkerDatabase
from marathon_api.initialize_hosted import initialize_empty, verify_initialized
from marathon_api.settings import Settings, WorkerSettings

ROOT = Path(__file__).resolve().parents[3]


def test_non_superuser_candidate_initialization_and_unchanged_worker_guards(tmp_path):
    dsn = os.environ.get("MARATHON_INITIALIZER_TEST_DSN")
    if not dsn:
        pytest.skip("Dedicated disposable PostgreSQL 17 initializer database required")
    credentials = {
        component: {"username": f"marathon_{component}", "password": secrets.token_urlsafe(32)}
        for component in ("app", "identity", "worker", "public")
    }
    with psycopg.connect(dsn, autocommit=True) as connection:
        assert connection.info.dbname.startswith("marathon_photo_test_")
        assert connection.info.server_version // 10000 == 17
        assert connection.execute(
            "SELECT rolsuper,rolbypassrls,rolcreaterole FROM pg_roles WHERE rolname=current_user"
        ).fetchone() == (False, False, True)
        module = runpy.run_path(str(ROOT / "scripts/prepare_rds_bootstrap_proposal.py"))
        changed_release = module["disposable_release"](tmp_path)
        guard = changed_release / "db/migrations/0008_mutation_identity_guard.sql"
        guard.write_bytes(guard.read_bytes() + b"\n-- unreviewed change\n")
        with pytest.raises(ValueError, match="hosted_bootstrap_role_guards_require_review"):
            initialize_empty(connection, changed_release, credentials, dsn)
        assert connection.execute("SELECT to_regnamespace('marathon')").fetchone()[0] is None
        initialize_empty(connection, ROOT, credentials, dsn)
        verify_initialized(connection)
        assert (
            connection.execute(
                "SELECT 1 FROM pg_roles WHERE rolname='marathon_initializer'"
            ).fetchone()
            is None
        )
        assert connection.execute(
            "SELECT rolcanlogin,rolsuper,rolcreaterole,rolbypassrls FROM pg_roles "
            "WHERE rolname='marathon_schema_owner'"
        ).fetchone() == (False, False, False, False)
        assert connection.execute(
            "SELECT r.rolname FROM pg_namespace n JOIN pg_roles r ON n.nspowner=r.oid "
            "WHERE n.nspname='marathon'"
        ).fetchone() == ("marathon_schema_owner",)
        with pytest.raises(ValueError, match="database_not_empty"):
            initialize_empty(connection, ROOT, credentials, dsn)
        urls = {
            component + "_dsn": URL.create(
                "postgresql+psycopg",
                username=value["username"],
                password=value["password"],
                host=connection.info.host,
                port=connection.info.port,
                database=connection.info.dbname,
            ).render_as_string(hide_password=False)
            for component, value in credentials.items()
        }
    database = Database(
        Settings(
            _env_file=None,
            app_dsn=urls["app_dsn"],
            identity_dsn=urls["identity_dsn"],
            public_dsn=urls["public_dsn"],
            locator_keys={"local": "x" * 32},
        )
    )
    worker = WorkerDatabase(WorkerSettings(_env_file=None, worker_dsn=urls["worker_dsn"]))
    try:
        database.verify()
        worker.verify()
        worker.verify_validation()
        worker.verify_cleanup()
        from marathon_api.worker.bib_rematch import verify_matching

        verify_matching(worker)
        # Runtime principals cannot assume the permanent owner or any definer.
        for engine in (database.app, database.identity, database.public, worker.worker):
            with engine.connect() as runtime:
                assert runtime.exec_driver_sql(
                    "SELECT NOT pg_has_role(session_user,'marathon_schema_owner','MEMBER') "
                    "AND NOT pg_has_role(session_user,'marathon_bib_matching','MEMBER')"
                ).scalar()

    finally:
        database.close()
        worker.close()
