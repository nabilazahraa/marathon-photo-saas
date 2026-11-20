"""Populated 0010 -> 0011 upgrade, replay, and late transactional rollback."""

import psycopg
import pytest
from alembic import command
from sqlalchemy.exc import DBAPIError
from test_migration_0008 import snapshot
from test_migration_0008 import upgrade_database as _upgrade_database  # noqa: F401


@pytest.fixture
def validation_upgrade(request):
    target, config, _, _ = request.getfixturevalue("_upgrade_database")
    command.upgrade(config, "0010")
    return target, config


def test_validation_migration_preserves_populated_data_and_is_replay_safe(validation_upgrade):
    target, config = validation_upgrade
    with psycopg.connect(target) as conn:
        before = snapshot(conn)[0]
    command.upgrade(config, "0011")
    with psycopg.connect(target) as conn:
        after = snapshot(conn, existing_tables=list(before))[0]
        for row in after["photo_upload_sessions"]:
            row[0].pop("source_filename", None)
        assert after == before
        assert conn.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
            "0011",
        )
        successful = snapshot(conn)
    command.upgrade(config, "0011")
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == successful


def test_validation_migration_late_failure_rolls_back_schema_grants_and_stamp(validation_upgrade):
    target, config = validation_upgrade
    with psycopg.connect(target) as conn:
        conn.execute("""CREATE FUNCTION public.reject_0011_stamp() RETURNS trigger LANGUAGE plpgsql
            AS $$ BEGIN IF NEW.version_num='0011' THEN
              IF to_regclass('marathon.photo_validation_jobs') IS NULL
                 OR NOT has_column_privilege('marathon_worker_role',
                     'marathon.photo_upload_sessions','id','SELECT')
              THEN RAISE EXCEPTION 'failure injection was not late'; END IF;
              RAISE EXCEPTION 'synthetic late 0011 failure';
            END IF; RETURN NEW; END $$;
            CREATE TRIGGER reject_0011_stamp BEFORE UPDATE ON public.alembic_version
              FOR EACH ROW EXECUTE FUNCTION public.reject_0011_stamp()""")
        before = snapshot(conn)
    with pytest.raises(DBAPIError) as caught:
        command.upgrade(config, "0011")
    assert caught.value.orig.sqlstate == "P0001"
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == before
        assert conn.execute(
            "SELECT to_regclass('marathon.photo_validation_jobs'),"
            "to_regclass('marathon.job_publications')"
        ).fetchone() == (None, None)
