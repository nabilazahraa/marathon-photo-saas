"""Protected 0009 read migration preserves populated data and all existing privileges."""

import psycopg
import pytest
from alembic import command
from sqlalchemy.exc import DBAPIError
from test_migration_0008 import snapshot, upgrade_database  # noqa: F401 -- real database fixture


def test_contract_read_upgrade_preserves_existing_data_acl_and_rls(upgrade_database):  # noqa: F811
    target, config, _, _ = upgrade_database
    command.upgrade(config, "0008")
    with psycopg.connect(target) as conn:
        before = snapshot(conn)
    command.upgrade(config, "0009")
    with psycopg.connect(target) as conn:
        after = snapshot(conn)
        assert after[0] == before[0]
        # Only the new function definition/owner/EXECUTE ACL may differ.
        added = [r for r in after[1][4] if r[0].startswith("marathon.admin_get_fee_contract(")]
        assert len(added) == 1
        after[1][4] = [r for r in after[1][4] if r not in added]
        assert after[1] == before[1]
        assert after[2] == ("0009",)
        successful = snapshot(conn)
    command.upgrade(config, "0009")
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == successful


def test_contract_read_late_failure_rolls_back_function_and_grants(upgrade_database):  # noqa: F811
    target, config, _, _ = upgrade_database
    command.upgrade(config, "0008")
    with psycopg.connect(target) as conn:
        conn.execute("""CREATE FUNCTION public.reject_0009_stamp() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN
              IF NEW.version_num='0009' THEN
                IF NOT has_function_privilege('marathon_identity_role',
                   'marathon.admin_get_fee_contract(uuid,uuid,uuid)','EXECUTE')
                THEN RAISE EXCEPTION 'failure injection was not late'; END IF;
                RAISE EXCEPTION 'synthetic late 0009 failure' USING ERRCODE='P0001';
              END IF;
              RETURN NEW;
            END $$;
            CREATE TRIGGER reject_0009_stamp BEFORE UPDATE ON public.alembic_version
            FOR EACH ROW EXECUTE FUNCTION public.reject_0009_stamp()""")
        before = snapshot(conn)
    with pytest.raises(DBAPIError) as error:
        command.upgrade(config, "0009")
    assert error.value.orig.sqlstate == "P0001"
    assert "synthetic late 0009 failure" in str(error.value.orig)
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == before
        assert conn.execute(
            "SELECT to_regprocedure('marathon.admin_get_fee_contract(uuid,uuid,uuid)')"
        ).fetchone() == (None,)
