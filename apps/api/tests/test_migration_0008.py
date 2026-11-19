"""Populated 0007 -> 0008 atomicity, including transactional role/grant rollback."""

import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from test_migration_0007 import populate

ROOT = Path(__file__).resolve().parents[3]


def snapshot(conn, *, ignore_role=None, existing_tables=None):
    """Data, all schema objects, column/table/function/schema ACLs and global roles.

    Ignoring the isolated owner after success permits only its intended new grants;
    original principals and their permissions must remain byte-for-byte equivalent.
    """
    tables = existing_tables or [
        r[0]
        for r in conn.execute(
            "SELECT relname FROM pg_class WHERE relnamespace='marathon'::regnamespace "
            "AND relkind='r' ORDER BY relname"
        )
    ]
    data = {
        table: conn.execute(
            sql.SQL("SELECT to_jsonb(t) FROM marathon.{} t ORDER BY to_jsonb(t)::text").format(
                sql.Identifier(table)
            )
        ).fetchall()
        for table in tables
    }
    catalog = [
        conn.execute(query, (ignore_role,)).fetchall()
        for query in (
            "SELECT nspname,a.grantor::regrole::text,a.grantee::regrole::text,"
            "a.privilege_type,a.is_grantable FROM pg_namespace n,"
            "LATERAL aclexplode(n.nspacl) a WHERE nspname='marathon' "
            "AND a.grantee<>coalesce(to_regrole(%s),0::oid) ORDER BY 1,2,3,4,5",
            "SELECT c.relname,c.relkind,c.relowner::regrole::text,c.relrowsecurity,"
            "c.relforcerowsecurity FROM pg_class c WHERE relnamespace='marathon'::regnamespace "
            "AND relname<>coalesce(%s,'') ORDER BY 1,2",
            "SELECT c.relname,a.grantor::regrole::text,a.grantee::regrole::text,a.privilege_type,"
            "a.is_grantable FROM pg_class c,LATERAL aclexplode(c.relacl) a "
            "WHERE relnamespace='marathon'::regnamespace "
            "AND a.grantee<>coalesce(to_regrole(%s),0::oid) "
            "ORDER BY 1,2,3,4,5",
            "SELECT c.relname,at.attname,a.grantor::regrole::text,a.grantee::regrole::text,"
            "a.privilege_type,a.is_grantable FROM pg_attribute at "
            "JOIN pg_class c ON c.oid=at.attrelid,"
            "LATERAL aclexplode(at.attacl) a WHERE c.relnamespace='marathon'::regnamespace "
            "AND a.grantee<>coalesce(to_regrole(%s),0::oid) ORDER BY 1,2,3,4,5,6",
            "SELECT p.oid::regprocedure::text,p.proowner::regrole::text,pg_get_functiondef(p.oid),"
            "p.proacl FROM pg_proc p WHERE pronamespace='marathon'::regnamespace "
            "AND p.proowner<>coalesce(to_regrole(%s),0::oid) ORDER BY 1",
            "SELECT * FROM pg_policies WHERE schemaname='marathon' AND "
            "NOT coalesce(%s,'')=ANY(roles) ORDER BY tablename,policyname",
            "SELECT typname,typtype,typrelid::regclass::text FROM pg_type "
            "WHERE typnamespace='marathon'::regnamespace AND typname<>coalesce(%s,'') ORDER BY 1",
            "SELECT rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,"
            "rolreplication,rolbypassrls,rolconfig FROM pg_roles "
            "WHERE rolname<>coalesce(%s,'') ORDER BY rolname",
            "SELECT roleid::regrole::text,member::regrole::text,grantor::regrole::text,"
            "admin_option,inherit_option,set_option FROM pg_auth_members "
            "WHERE roleid<>coalesce(to_regrole(%s),0::oid) ORDER BY 1,2,3",
        )
    ]
    version = conn.execute("SELECT version_num FROM public.alembic_version").fetchone()
    return data, catalog, version


@pytest.fixture
def upgrade_database(monkeypatch, settings):
    source = os.environ["MARATHON_TEST_DSN"]
    parts = conninfo_to_dict(source)
    assert parts["dbname"].startswith("marathon_photo_test_")
    assert parts.get("host") in {"localhost", "127.0.0.1", "db"}
    database = f"marathon_photo_test_upgrade_{uuid4().hex}"
    target = make_conninfo(source, dbname=database)
    admin = make_conninfo(source, dbname="postgres")
    role, auxiliary = f"mp_guard_{uuid4().hex}", f"mp_guard_aux_{uuid4().hex}"
    config = Config(str(ROOT / "alembic.ini"))

    # Roles are cluster-wide. Never change the existing real guard role, which may
    # own objects in another database. Rename ONLY that role in actual migration SQL.
    # No query results or DDL execution are mocked; the Alembic revision is unchanged.
    def isolate_role(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("-- P2-019/P2-020 review fixes."):
            statement = statement.replace("marathon_mutation_guard", role)
        return statement, parameters

    event.listen(Engine, "before_cursor_execute", isolate_role, retval=True)
    created = False
    try:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            created = True
        with psycopg.connect(target) as conn:
            conn.execute((ROOT / "docs/database/marathon_photo_schema_v0_2.sql").read_text())
        monkeypatch.setenv("MARATHON_MIGRATION_DSN", target)
        command.upgrade(config, "0007")
        with psycopg.connect(target) as conn:
            populate(conn)
        yield target, config, role, auxiliary
    finally:
        event.remove(Engine, "before_cursor_execute", isolate_role)
        with psycopg.connect(admin, autocommit=True) as conn:
            if created:
                assert database.startswith("marathon_photo_test_upgrade_")
                conn.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database))
                )
            for name in (role, auxiliary):
                assert name.startswith("mp_guard_")
                conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(name)))


def assert_absent(conn):
    assert conn.execute(
        "SELECT to_regclass('marathon.mutation_identity_tickets'), "
        "to_regprocedure('marathon.lock_mutation_identity(uuid)'), "
        "to_regprocedure('marathon.issue_mutation_identity_ticket(text,uuid,integer,xid8,name)')"
    ).fetchone() == (None, None, None)


@pytest.mark.parametrize("preexisting", [False, True])
def test_populated_0008_late_failure_rolls_back_objects_grants_and_stamp(
    upgrade_database, preexisting
):
    target, config, role, _ = upgrade_database
    with psycopg.connect(target) as conn:
        if preexisting:
            conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
        conn.execute("""CREATE FUNCTION public.reject_0008_stamp() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN
              IF NEW.version_num='0008' THEN
                IF to_regclass('marathon.mutation_identity_tickets') IS NULL
                  OR NOT EXISTS (SELECT FROM pg_proc p,LATERAL aclexplode(p.proacl) a
                    WHERE p.oid=to_regprocedure('marathon.lock_mutation_identity(uuid)')
                    AND a.grantee='marathon_app_role'::regrole AND a.privilege_type='EXECUTE')
                  OR NOT EXISTS (SELECT FROM pg_proc p,LATERAL aclexplode(p.proacl) a
                    WHERE p.oid=to_regprocedure(
                      'marathon.issue_mutation_identity_ticket(text,uuid,integer,xid8,name)')
                    AND a.grantee='marathon_identity_role'::regrole AND a.privilege_type='EXECUTE')
                THEN RAISE EXCEPTION 'failure injection was not late'; END IF;
                RAISE EXCEPTION 'synthetic late 0008 stamp failure' USING ERRCODE='P0001';
              END IF;
              RETURN NEW;
            END $$;
            CREATE TRIGGER reject_0008_stamp BEFORE UPDATE ON public.alembic_version
            FOR EACH ROW EXECUTE FUNCTION public.reject_0008_stamp()""")
        before = snapshot(conn)
    with pytest.raises(DBAPIError) as error:
        command.upgrade(config, "0008")
    assert error.value.orig.sqlstate == "P0001"
    assert "synthetic late 0008 stamp failure" in str(error.value.orig)
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == before
        assert_absent(conn)
        assert conn.execute(
            "SELECT EXISTS(SELECT FROM pg_roles WHERE rolname=%s)", (role,)
        ).fetchone() == (preexisting,)
        conn.execute(
            "DROP TRIGGER reject_0008_stamp ON public.alembic_version; "
            "DROP FUNCTION public.reject_0008_stamp()"
        )
        baseline = snapshot(conn, ignore_role=role)
    command.upgrade(config, "0008")
    with psycopg.connect(target) as conn:
        after = snapshot(conn, ignore_role=role, existing_tables=list(baseline[0]))
        assert after[0] == baseline[0]
        # Filter the intended new relation/type/index and its owner ACLs only.
        for index in (1, 2, 6):
            after[1][index] = [
                r
                for r in after[1][index]
                if not r[0].lstrip("_").startswith("mutation_identity_tickets")
            ]
        assert after[1] == baseline[1]
        assert after[2] == ("0008",)
        assert conn.execute(
            "SELECT relrowsecurity,relforcerowsecurity FROM pg_class "
            "WHERE oid='marathon.mutation_identity_tickets'::regclass"
        ).fetchone() == (True, True)
        assert conn.execute(
            "SELECT DISTINCT proowner::regrole::text,prosecdef,proconfig "
            "FROM pg_proc WHERE pronamespace='marathon'::regnamespace "
            "AND proname IN ('lock_mutation_identity','issue_mutation_identity_ticket')"
        ).fetchall() == [(role, True, ["search_path=pg_catalog, marathon, pg_temp"])]
        successful = snapshot(conn)
    command.upgrade(config, "0008")
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == successful  # Retry after success is a no-op.


@pytest.mark.parametrize(
    "unsafe",
    [
        "LOGIN",
        "SUPERUSER",
        "BYPASSRLS",
        "CREATEDB",
        "CREATEROLE",
        "REPLICATION",
        "incoming",
        "outgoing",
    ],
)
def test_0008_rejects_unsafe_existing_guard_owner(upgrade_database, unsafe):
    target, config, role, auxiliary = upgrade_database
    with psycopg.connect(target) as conn:
        conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
        if unsafe in {"incoming", "outgoing"}:
            conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(auxiliary)))
            parent, member = (role, auxiliary) if unsafe == "incoming" else (auxiliary, role)
            conn.execute(
                sql.SQL("GRANT {} TO {}").format(sql.Identifier(parent), sql.Identifier(member))
            )
        else:
            conn.execute(sql.SQL("ALTER ROLE {} " + unsafe).format(sql.Identifier(role)))
        before = snapshot(conn)
    with pytest.raises(DBAPIError) as error:
        command.upgrade(config, "0008")
    assert "unsafe mutation guard role" in str(error.value.orig)
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == before
        assert_absent(conn)
