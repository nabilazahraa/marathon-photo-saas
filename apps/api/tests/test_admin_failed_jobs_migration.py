"""0013 -> 0014 upgrade, no work replay, transactional privilege rollback, head replay."""

import psycopg
import pytest
from alembic import command
from sqlalchemy.exc import DBAPIError
from test_migration_0008 import snapshot
from test_migration_0008 import upgrade_database as _upgrade_database  # noqa: F401


@pytest.fixture
def failed_jobs_upgrade(request):
    target, config, _, _ = request.getfixturevalue("_upgrade_database")
    command.upgrade(config, "0013")
    return target, config


def test_failed_jobs_migration_upgrade_preserves_rows_and_replays(failed_jobs_upgrade):
    target, config = failed_jobs_upgrade
    with psycopg.connect(target) as connection:
        before = snapshot(connection)[0]
        old_function = connection.execute(
            "SELECT pg_get_functiondef('marathon.retry_upload_cleanup(uuid,uuid)'::regprocedure)"
        ).fetchone()
    command.upgrade(config, "0014")
    with psycopg.connect(target) as connection:
        assert snapshot(connection)[0] == before
        assert connection.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
            "0014",
        )
        assert (
            connection.execute(
                "SELECT pg_get_functiondef("
                "'marathon.retry_upload_cleanup(uuid,uuid)'::regprocedure)"
            ).fetchone()
            == old_function
        )
        successful = snapshot(connection)
    command.upgrade(config, "0014")
    with psycopg.connect(target) as connection:
        assert snapshot(connection) == successful


def test_failed_jobs_migration_late_failure_rolls_back_grants_and_functions(failed_jobs_upgrade):
    target, config = failed_jobs_upgrade
    with psycopg.connect(target) as connection:
        connection.execute("""CREATE FUNCTION public.reject_0014_stamp() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN IF NEW.version_num='0014' THEN
          IF to_regprocedure('marathon.admin_retry_failed_job(uuid,text,uuid)') IS NULL THEN
            RAISE EXCEPTION 'injection not late'; END IF;
          RAISE EXCEPTION 'synthetic late 0014 failure'; END IF; RETURN NEW; END $$;
        CREATE TRIGGER reject_0014_stamp BEFORE UPDATE ON public.alembic_version
          FOR EACH ROW EXECUTE FUNCTION public.reject_0014_stamp()""")
        before = snapshot(connection)
    with pytest.raises(DBAPIError) as caught:
        command.upgrade(config, "0014")
    assert caught.value.orig.sqlstate == "P0001"
    with psycopg.connect(target) as connection:
        assert snapshot(connection) == before
        assert connection.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
            "0013",
        )
