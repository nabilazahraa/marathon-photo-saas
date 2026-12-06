"""Real PostgreSQL 17 QA for the 0017 function-authority bridge.

Requires MARATHON_STAGE3_MIGRATION_TEST_ADMIN_DSN: a superuser DSN for a
dedicated disposable loopback cluster (never development or hosted). The test
creates a marathon_photo_test_* database, a non-superuser CREATEROLE
marathon_bootstrap and initializes a faithful 0016 schema, then removes them.

RDS's master reports ADMIN on non-superuser roles without a membership row;
vanilla PostgreSQL cannot express that, so the emulation is an ADMIN-only,
noninherited, non-SET row granted by the cluster superuser. Hosted capability is
proved only by the separately approved restore rehearsal, not by this test.
"""

from __future__ import annotations

import os
import secrets
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "apps/api/src"))
import migrate_0017 as m  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ADMIN_DSN = os.environ.get("MARATHON_STAGE3_MIGRATION_TEST_ADMIN_DSN")
pytestmark = pytest.mark.skipif(not ADMIN_DSN, reason="disposable PG17 cluster required")


def release_0016(tmp_path: Path) -> Path:
    release = tmp_path / "release0016"
    shutil.copytree(ROOT / "db/migrations", release / "db/migrations")
    shutil.copytree(ROOT / "docs/database", release / "docs/database")
    shutil.copy2(ROOT / "alembic.ini", release / "alembic.ini")
    (release / "docs/exec-plans").mkdir(parents=True)
    shutil.copy2(
        ROOT / "docs/exec-plans/p3-rds-bootstrap-guard-hashes.json",
        release / "docs/exec-plans/p3-rds-bootstrap-guard-hashes.json",
    )
    for name in ("0017_photo_deletion.sql", "versions/0017_photo_deletion.py"):
        (release / "db/migrations" / name).unlink()
    return release


@pytest.fixture
def database(tmp_path, monkeypatch):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from marathon_api import initialize_hosted

    admin = psycopg.connect(ADMIN_DSN, autocommit=True)
    assert admin.info.host in {"127.0.0.1", "::1"}
    assert admin.info.server_version // 10000 == 17
    assert admin.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()[0]
    name = f"marathon_photo_test_{secrets.token_hex(6)}"
    password = secrets.token_urlsafe(32)
    # Roles are cluster-wide: refuse any cluster that already holds project roles
    # or a development database, so a mistaken DSN cannot alter real principals.
    if admin.execute(
        "SELECT 1 FROM pg_roles WHERE rolname LIKE 'marathon\\_%' UNION ALL "
        "SELECT 1 FROM pg_database WHERE datname NOT IN ('postgres','template0','template1')"
    ).fetchone():
        admin.close()
        pytest.fail("cluster is not empty and disposable; refusing to run")
    admin.execute(
        sql.SQL(
            "CREATE ROLE marathon_bootstrap LOGIN NOSUPERUSER CREATEROLE NOCREATEDB "
            "INHERIT NOBYPASSRLS NOREPLICATION PASSWORD {}"
        ).format(sql.Literal(password))
    )
    admin.execute(
        sql.SQL("CREATE DATABASE {} OWNER marathon_bootstrap").format(sql.Identifier(name))
    )
    parameters = conninfo_to_dict(ADMIN_DSN)
    parameters.update(user="marathon_bootstrap", password=password, dbname=name)
    dsn = make_conninfo(**parameters)
    admin_db = psycopg.connect(
        make_conninfo(**{**conninfo_to_dict(ADMIN_DSN), "dbname": name}), autocommit=True
    )
    bootstrap = psycopg.connect(dsn, autocommit=True)
    try:
        monkeypatch.setattr(initialize_hosted, "EXPECTED_HEAD", "0016")
        credentials = {
            component: {"username": f"marathon_{component}", "password": secrets.token_urlsafe(32)}
            for component in ("app", "identity", "worker", "public")
        }
        initialize_hosted.initialize_empty(bootstrap, release_0016(tmp_path), credentials, dsn)
        monkeypatch.setattr(initialize_hosted, "EXPECTED_HEAD", "0017")
        yield bootstrap, admin_db, dsn
    finally:
        bootstrap.close()
        admin_db.close()
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
        for (role,) in admin.execute(
            "SELECT rolname FROM pg_roles WHERE rolname LIKE 'marathon\\_%' "
            "ORDER BY rolname='marathon_bootstrap',rolname"
        ).fetchall():
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
        admin.close()


def emulate_rds_admin(admin_db) -> None:
    admin_db.execute(
        f"GRANT {m.FUNCTION_OWNER} TO marathon_bootstrap WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
    )


def state(connection) -> tuple:
    snapshot = m.catalog_snapshot(connection)
    head = connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
    temporary = connection.execute(
        "SELECT rolname FROM pg_roles WHERE rolname=ANY(%s)", ([m.INITIALIZER],)
    ).fetchall()
    return snapshot, head, temporary


def test_without_owner_admin_stops_before_any_setup(database):
    bootstrap, _, dsn = database
    before = state(bootstrap)
    with pytest.raises(m.MigrationFailure) as error:
        m.migrate_existing(bootstrap, ROOT, dsn, local_test=True)
    assert str(error.value) == "required_function_grant_authority_unavailable"
    assert not any(error.value.evidence.values())
    assert state(bootstrap) == before


@pytest.mark.parametrize("phase", ["during_setup", "after_setup"])
def test_failure_before_alembic_removes_bridge(database, phase):
    bootstrap, admin_db, dsn = database
    emulate_rds_admin(admin_db)
    before = state(bootstrap)

    def fail(current: str) -> None:
        if current == phase:
            raise RuntimeError("qa")

    with pytest.raises(m.MigrationFailure) as error:
        m.migrate_existing(bootstrap, ROOT, dsn, local_test=True, failure_hook=fail)
    assert str(error.value) == "migration_stopped_inspect_without_retry"
    assert state(bootstrap) == before
    assert [tuple(r) for r in before[0]["function_acl"]] == m.BASELINE_FUNCTION_ACL


def test_restore_failure_is_reported_and_bridge_is_visible(database):
    bootstrap, admin_db, dsn = database
    emulate_rds_admin(admin_db)

    def fail(current: str) -> None:
        if current == "before_authority_restore":
            raise RuntimeError("qa")

    with pytest.raises(m.MigrationFailure) as error:
        m.migrate_existing(bootstrap, ROOT, dsn, local_test=True, failure_hook=fail)
    assert str(error.value) == "function_authority_restore_pending_inspect_without_retry"
    assert error.value.evidence["migration_committed"] is True
    assert error.value.evidence["authority_restored"] is False
    acl = [tuple(r) for r in m.catalog_snapshot(bootstrap)["function_acl"]]
    assert (m.SCHEMA_OWNER, m.FUNCTION_OWNER, "EXECUTE", True) in acl
    # Attended recovery uses the same reviewed transaction, then verifies.
    before = m.catalog_snapshot(bootstrap)
    m.restore_function_authority(bootstrap, before)
    assert [tuple(r) for r in m.catalog_snapshot(bootstrap)["function_acl"]] == (
        m.MIGRATED_FUNCTION_ACL
    )


def test_successful_migration_keeps_owner_grant_and_no_membership(database):
    bootstrap, admin_db, dsn = database
    emulate_rds_admin(admin_db)
    before = m.catalog_snapshot(bootstrap)
    evidence = m.migrate_existing(bootstrap, ROOT, dsn, local_test=True)
    assert evidence == dict.fromkeys(evidence, True) and "authority_restored" in evidence
    after = m.catalog_snapshot(bootstrap)
    assert after["members"] == before["members"]
    assert after["function_owner"] == before["function_owner"]
    assert [tuple(r) for r in after["function_acl"]] == m.MIGRATED_FUNCTION_ACL
    oid = bootstrap.execute(m.FUNCTION_OID).fetchone()[0]
    assert admin_db.execute(
        "SELECT has_function_privilege(%s,%s,'EXECUTE'),"
        "has_function_privilege(%s,%s,'EXECUTE'),pg_has_role('marathon_bootstrap',%s,'SET')",
        (m.DELETION_AUTHORITY, oid, m.SCHEMA_OWNER, oid, m.FUNCTION_OWNER),
    ).fetchone() == (True, False, False)
    assert bootstrap.execute("SELECT version_num FROM public.alembic_version").fetchall() == [
        ("0017",)
    ]


@pytest.mark.parametrize("phase", ["before_cleanup", "during_cleanup"])
def test_cleanup_failure_still_removes_bridge(database, phase):
    bootstrap, admin_db, dsn = database
    emulate_rds_admin(admin_db)

    def fail(current: str) -> None:
        if current == phase:
            raise RuntimeError("qa")

    with pytest.raises(m.MigrationFailure) as error:
        m.migrate_existing(bootstrap, ROOT, dsn, local_test=True, failure_hook=fail)
    assert str(error.value) == "migration_cleanup_pending_inspect_without_retry"
    assert error.value.evidence["authority_restored"] is True
    assert error.value.evidence["cleanup_completed"] is False
    acl = [tuple(r) for r in m.catalog_snapshot(bootstrap)["function_acl"]]
    assert acl == m.MIGRATED_FUNCTION_ACL


def test_precheck_rejects_membership_drift(database):
    bootstrap, admin_db, _ = database
    emulate_rds_admin(admin_db)
    assert m.function_authority_available(bootstrap, local_test=True)
    # Hosted mode requires zero old-definer rows; the emulation row is drift there.
    assert not m.function_authority_available(bootstrap, local_test=False)
    admin_db.execute(
        f"GRANT {m.FUNCTION_OWNER} TO marathon_app WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
    )
    assert not m.function_authority_available(bootstrap, local_test=True)
