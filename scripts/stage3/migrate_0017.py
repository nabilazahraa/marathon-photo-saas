"""Narrow, separately approved private ECS in-place 0016 -> 0017 operator.

Package preparation is offline. Live use requires an authenticated exact-target
request, reviewed image/source seal, independent review/QA and owner approval.
The empty-database initializer and approved migration sources remain untouched.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import secrets
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

ACCOUNT = "089296488629"
REGION = "us-east-1"
DATABASE = "marathon_photo_dev"
SOURCE_COMMIT = "406fc78292f6d92500c3cfee6622ef241bf1236c"
SOURCE_HEAD = "0016"
TARGET_HEAD = "0017"
TARGETS = ("marathonphotodev-database-v1", "marathonphotodev-restore-20261206")
INITIALIZER = "marathon_initializer"
SCHEMA_OWNER = "marathon_schema_owner"
DELETION_AUTHORITY = "marathon_photo_deletion"
FUNCTION_OWNER = "marathon_platform_admin_resolver"
FAILED_JOB_RESOLVER = "marathon_failed_job_resolver"
FUNCTION = "marathon.assert_platform_admin(uuid)"
FUNCTION_OID = (
    "SELECT p.oid FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n "
    "ON n.oid=p.pronamespace WHERE n.nspname='marathon' "
    "AND p.proname='assert_platform_admin' AND p.proargtypes='2950'::oidvector"
)
BASELINE_FUNCTION_ACL = [
    (FAILED_JOB_RESOLVER, FUNCTION_OWNER, "EXECUTE", False),
    (FUNCTION_OWNER, FUNCTION_OWNER, "EXECUTE", False),
]
MIGRATED_FUNCTION_ACL = sorted(
    [*BASELINE_FUNCTION_ACL, (DELETION_AUTHORITY, FUNCTION_OWNER, "EXECUTE", False)]
)
PINNED = {
    "db/migrations/0017_photo_deletion.sql": (
        "4970890a185792a7104397ffe10f646aea75e171b30b74331b6a297e03ca3627"
    ),
    "db/migrations/versions/0017_photo_deletion.py": (
        "eeeb3c2c63dabefce2b9155e209ef406d486617efcfb542d920d0680850183ae"
    ),
    "db/migrations/env.py": ("8ad898c0f022ab2b13bbbb01ca770898753bfc99da842bfaa0e17d1f3014a490"),
    "docs/database/baseline-sha256.json": (
        "10c951e75e0b6bac4590b195f350dbf3425ac62a274de0d4fba5c0b65f79eef7"
    ),
}


def require(value: bool, label: str) -> None:
    if not value:
        raise ValueError(label)


def source_path(root: Path, name: str) -> Path:
    path = (root / name).resolve()
    require(path.is_relative_to(root), "source_path_outside_release")
    require(path.is_file(), "source_file_unavailable")
    return path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(root: Path, target: str) -> dict[str, object]:
    """Validate committed migration sources without importing/executing them."""
    root = root.resolve(strict=True)
    require(target in TARGETS, "database_target_not_permitted")
    for name, expected in PINNED.items():
        require(digest(source_path(root, name)) == expected, "merged_source_hash_mismatch")
    baseline = json.loads(
        source_path(root, "docs/database/baseline-sha256.json").read_text("utf-8")
    )
    require(isinstance(baseline, dict) and bool(baseline), "baseline_manifest_invalid")
    for name, expected in baseline.items():
        require(digest(source_path(root, name)) == expected, "frozen_baseline_hash_mismatch")
    revisions: dict[str, str | None] = {}
    for path in sorted((root / "db/migrations/versions").glob("*.py")):
        assignments = {}
        for node in ast.parse(path.read_text("utf-8")).body:
            if isinstance(node, ast.Assign):
                for variable in node.targets:
                    if isinstance(variable, ast.Name) and variable.id in {
                        "revision",
                        "down_revision",
                    }:
                        assignments[variable.id] = ast.literal_eval(node.value)
        require(set(assignments) == {"revision", "down_revision"}, "migration_chain_invalid")
        revision = assignments["revision"]
        require(isinstance(revision, str) and revision not in revisions, "migration_chain_invalid")
        revisions[revision] = assignments["down_revision"]
    require(
        revisions
        == {
            f"{number:04d}": None if number == 1 else f"{number - 1:04d}" for number in range(1, 18)
        },
        "migration_chain_invalid",
    )
    sources = sorted(
        path
        for path in (root / "db/migrations").rglob("*")
        if path.is_file() and path.suffix in {".sql", ".py"} and "__pycache__" not in path.parts
    )
    source_hashes = {path.relative_to(root).as_posix(): digest(path) for path in sources}
    for name in (*baseline, *PINNED, "alembic.ini"):
        source_hashes[name] = digest(source_path(root, name))
    return {
        "operation": "private_ecs_in_place_0017_preparation_v1",
        "account": ACCOUNT,
        "region": REGION,
        "database": DATABASE,
        "instance_id": target,
        "merged_commit": SOURCE_COMMIT,
        "from_revision": SOURCE_HEAD,
        "to_revision": TARGET_HEAD,
        "source_hashes": dict(sorted(source_hashes.items())),
        "source_package_checks_passed": True,
        "aws_calls": False,
        "database_connections": False,
        "database_mutations": False,
        "live_execution_requires_separate_review_and_approval": True,
        "separate_approval_required": True,
        "blockers": [
            "exact_source_seal_and_immutable_operator_image",
            "independent_protected_security_review",
            "disposable_postgresql_rollback_and_role_cleanup_qa",
            "restore_rehearsal_and_exact_target_backup_binding",
            "owner_exact_head_and_operation_specific_production_aws_approval",
        ],
    }


class MigrationFailure(RuntimeError):
    """Fixed diagnostic label and non-sensitive committed-phase evidence only."""

    def __init__(self, label: str, evidence: dict[str, bool]):
        super().__init__(label)
        self.evidence = evidence.copy()


def catalog_snapshot(connection: Any) -> dict[str, list[Any]]:
    """Catalog-only snapshot: never includes rows, passwords, function SQL or keys."""
    queries = {
        "roles": "SELECT rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,"
        "rolreplication,rolbypassrls FROM pg_roles ORDER BY rolname",
        "members": "SELECT r.rolname,u.rolname,g.rolname,m.admin_option,m.inherit_option,"
        "m.set_option FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.roleid "
        "JOIN pg_roles u ON u.oid=m.member JOIN pg_roles g ON g.oid=m.grantor "
        "ORDER BY r.rolname,u.rolname,g.rolname",
        "relations": "SELECT n.nspname,c.relname,pg_get_userbyid(c.relowner),"
        "c.relrowsecurity,c.relforcerowsecurity,c.relkind::text FROM pg_class c "
        "JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname IN ('marathon','public') ORDER BY n.nspname,c.relname",
        "function_acl": "SELECT pg_get_userbyid(a.grantee),pg_get_userbyid(a.grantor),"
        "a.privilege_type,a.is_grantable FROM pg_catalog.pg_proc p CROSS JOIN LATERAL "
        "aclexplode(COALESCE(p.proacl,acldefault('f',p.proowner))) a "
        f"WHERE p.oid=({FUNCTION_OID}) ORDER BY 1,2,3,4",
        "function_owner": "SELECT pg_get_userbyid(p.proowner),p.prosecdef,md5(p.prosrc) "
        f"FROM pg_catalog.pg_proc p WHERE p.oid=({FUNCTION_OID})",
        "policies": "SELECT n.nspname,c.relname,p.polname,p.polcmd::text,p.polpermissive,"
        "p.polroles::text,p.polqual::text,p.polwithcheck::text FROM pg_policy p "
        "JOIN pg_class c ON c.oid=p.polrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname='marathon' ORDER BY c.relname,p.polname",
    }
    return {name: connection.execute(query).fetchall() for name, query in queries.items()}


def check_after(connection: Any, before: dict[str, list[Any]], committed: bool) -> None:
    after = catalog_snapshot(connection)
    if not committed:
        require(after == before, "rollback_catalog_mismatch")
        require(
            connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
            == [(SOURCE_HEAD,)],
            "rollback_head_mismatch",
        )
        return
    require(after["members"] == before["members"], "membership_cleanup_mismatch")
    require(after["function_owner"] == before["function_owner"], "function_owner_changed")
    require(
        [tuple(row) for row in after["function_acl"]] == MIGRATED_FUNCTION_ACL,
        "function_acl_mismatch",
    )
    extra_role = [row for row in after["roles"] if row not in before["roles"]]
    require(
        extra_role == [(DELETION_AUTHORITY, False, True, False, False, False, False, False)]
        and all(row in after["roles"] for row in before["roles"]),
        "role_cleanup_mismatch",
    )
    require(
        all(row in after["relations"] for row in before["relations"]),
        "existing_ownership_or_rls_changed",
    )
    require(
        all(row in after["policies"] for row in before["policies"]),
        "existing_policy_changed",
    )
    require(
        connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
        == [(TARGET_HEAD,)],
        "migration_head_mismatch",
    )
    require(
        connection.execute(
            "SELECT c.relname,pg_get_userbyid(c.relowner),c.relrowsecurity,"
            "c.relforcerowsecurity FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n "
            "ON n.oid=c.relnamespace WHERE n.nspname='marathon' AND c.relkind='r' "
            "AND c.relname IN ('photo_deletions','photo_variant_uploads') ORDER BY c.relname"
        ).fetchall()
        == [
            ("photo_deletions", SCHEMA_OWNER, True, True),
            ("photo_variant_uploads", SCHEMA_OWNER, True, True),
        ],
        "new_table_contract_mismatch",
    )


OWNER_MEMBERSHIPS = (
    "SELECT r.rolname,u.rolname,g.rolname,m.admin_option,m.inherit_option,m.set_option "
    "FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.roleid JOIN pg_roles u ON u.oid=m.member "
    "JOIN pg_roles g ON g.oid=m.grantor WHERE r.rolname=%s OR u.rolname=%s ORDER BY 1,2,3"
)


def owner_memberships(connection: Any) -> list[Any]:
    """Every membership row in which the old definer is the role or the member."""
    return connection.execute(OWNER_MEMBERSHIPS, (FUNCTION_OWNER, FUNCTION_OWNER)).fetchall()


def function_authority_available(connection: Any, *, local_test: bool = False) -> bool:
    """SELECT-only: exact owner/ACL and bootstrap ADMIN (not SET/INHERIT) on its owner.

    RDS PostgreSQL's master reports ADMIN on non-superuser roles without a
    pg_auth_members row. No role may currently SET/INHERIT the old definer.
    """
    row = connection.execute(
        "SELECT pg_get_userbyid(p.proowner)=%s AND p.prosecdef,"
        "pg_has_role(session_user,%s,'MEMBER WITH ADMIN OPTION'),"
        "NOT pg_has_role(session_user,%s,'SET') AND NOT pg_has_role(session_user,%s,'USAGE'),"
        "NOT EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.roleid=p.proowner "
        "AND (m.set_option OR m.inherit_option)),"
        "NOT EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.member=p.proowner) "
        f"FROM pg_catalog.pg_proc p WHERE p.oid=({FUNCTION_OID})",
        (FUNCTION_OWNER, FUNCTION_OWNER, FUNCTION_OWNER, FUNCTION_OWNER),
    ).fetchone()
    acl = catalog_snapshot(connection)["function_acl"]
    # Hosted RDS: ADMIN comes from the master's provider capability and the old
    # definer has zero membership rows. Any row is drift and stops the operator.
    # Local emulation alone may carry bootstrap's single ADMIN-only row.
    allowed = (
        [[(FUNCTION_OWNER, "marathon_bootstrap", True, False, False)], []] if local_test else [[]]
    )
    rows = [(r[0], r[1], r[3], r[4], r[5]) for r in owner_memberships(connection)]
    return (
        rows in allowed
        and row is not None
        and all(value is True for value in row)
        and [tuple(item) for item in acl] == BASELINE_FUNCTION_ACL
    )


def as_function_owner(connection: Any, statements: list[Any]) -> None:
    """Run exact statements as the old definer inside the caller's transaction.

    Bootstrap takes SET-only, noninherited, nonadmin membership, issues only the
    reviewed function ACL statements and revokes the membership before commit,
    so no old-definer membership is ever committed or visible to other sessions.
    """
    from psycopg import sql

    owner = sql.Identifier(FUNCTION_OWNER)
    baseline = owner_memberships(connection)
    connection.execute(
        sql.SQL("GRANT {} TO marathon_bootstrap WITH ADMIN FALSE, INHERIT FALSE, SET TRUE").format(
            owner
        )
    )
    connection.execute(sql.SQL("SET LOCAL ROLE {}").format(owner))
    require(
        connection.execute("SELECT current_user,session_user").fetchone()
        == (FUNCTION_OWNER, "marathon_bootstrap"),
        "function_owner_role_mismatch",
    )
    for statement in statements:
        connection.execute(statement)
    connection.execute("RESET ROLE")
    connection.execute(sql.SQL("REVOKE {} FROM marathon_bootstrap").format(owner))
    # A REVOKE matching no row is only a WARNING; prove removal before COMMIT.
    require(
        owner_memberships(connection) == baseline
        and connection.execute(
            "SELECT pg_has_role(session_user,%s,'SET')", (FUNCTION_OWNER,)
        ).fetchone()
        == (False,),
        "function_owner_membership_not_removed",
    )


def restore_function_authority(connection: Any, before: dict[str, list[Any]]) -> None:
    """Remove the temporary schema-owner grant option; keep 0017's intended grant.

    If 0017 committed, the owner first grants EXECUTE directly to the new
    deletion definer, so REVOKE ... CASCADE removes only the schema-owner bridge
    and its dependent duplicate. Decided from database state, not phase flags.
    """
    from psycopg import sql

    migrated = (
        connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
        == [(TARGET_HEAD,)]
        and connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname=%s", (DELETION_AUTHORITY,)
        ).fetchone()
        is not None
    )
    statements = []
    if migrated:
        statements.append(
            sql.SQL("GRANT EXECUTE ON FUNCTION {} TO {}").format(
                sql.SQL(FUNCTION), sql.Identifier(DELETION_AUTHORITY)
            )
        )
    statements.append(
        sql.SQL("REVOKE EXECUTE ON FUNCTION {} FROM {} CASCADE").format(
            sql.SQL(FUNCTION), sql.Identifier(SCHEMA_OWNER)
        )
    )
    with connection.transaction():
        as_function_owner(connection, statements)
        after = catalog_snapshot(connection)
        # Compare only old-definer rows: a pending temporary-initializer
        # membership after failed cleanup must not block removing the bridge.
        old = [row for row in before["members"] if FUNCTION_OWNER in (row[0], row[1])]
        require(
            [tuple(row) for row in owner_memberships(connection)] == [tuple(r) for r in old],
            "function_authority_membership_mismatch",
        )
        require(
            [tuple(row) for row in after["function_acl"]]
            == (MIGRATED_FUNCTION_ACL if migrated else BASELINE_FUNCTION_ACL),
            "function_authority_acl_mismatch",
        )


def migrate_existing(
    connection: Any,
    root: Path,
    migration_dsn: str,
    *,
    local_test: bool = False,
    failure_hook: Callable[[str], None] | None = None,
) -> dict[str, bool]:
    """Apply only reviewed 0017 with actual Alembic; no baseline replay or reset.

    ``local_test`` permits only a loopback marathon_photo_test_* database.
    ``failure_hook`` is an in-process QA seam, never accepted by hosted CLI/request.
    Temporary setup, Alembic DDL/version and cleanup have separate commit boundaries.
    """
    import psycopg
    from alembic import command
    from alembic.config import Config
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    evidence = {
        "setup_committed": False,
        "migration_committed": False,
        "cleanup_completed": False,
        "catalog_verified": False,
        "temporary_login_disabled": False,
        "authority_restored": False,
    }
    locked = False
    authority_failed = False
    before = None
    failed = False
    failure_label = "migration_stopped_inspect_without_retry"
    cleanup_failed = False
    hook = failure_hook or (lambda phase: None)
    try:
        require(connection.autocommit, "bootstrap_autocommit_required")
        require(connection.info.server_version // 10000 == 17, "server_version_mismatch")
        if local_test:
            require(
                connection.info.host in {"127.0.0.1", "::1"}
                and connection.info.dbname.startswith("marathon_photo_test_"),
                "disposable_database_required",
            )
        else:
            require(connection.info.dbname == DATABASE, "database_name_mismatch")
        prepare(root, TARGETS[0])
        require(
            connection.execute(
                "SELECT rolname,rolsuper,rolbypassrls,rolcreaterole,"
                "rolcanlogin,rolreplication FROM pg_roles "
                "WHERE rolname=current_user AND current_user=session_user"
            ).fetchone()
            == ("marathon_bootstrap", False, False, True, True, False),
            "unsafe_bootstrap_principal",
        )
        require(
            connection.execute("SELECT pg_try_advisory_lock(731961,16)").fetchone() == (True,),
            "migration_busy",
        )
        locked = True
        require(
            connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
            == [(SOURCE_HEAD,)],
            "expected_head_0016_required",
        )
        require(
            connection.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=ANY(%s)",
                ([INITIALIZER, DELETION_AUTHORITY],),
            ).fetchone()
            is None,
            "preexisting_migration_authority",
        )
        require(
            connection.execute(
                "SELECT rolcanlogin,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb,"
                "rolreplication FROM pg_roles WHERE rolname=%s",
                (SCHEMA_OWNER,),
            ).fetchone()
            == (False, False, False, False, False, False),
            "unsafe_schema_owner",
        )
        # 0017 grants this existing function to its new definer. Owning the
        # schema is not authority to grant a different definer's function, and
        # the old definer has zero committed memberships. Stop before creating
        # any temporary role unless bootstrap can take transaction-scoped SET.
        require(
            function_authority_available(connection, local_test=local_test),
            "required_function_grant_authority_unavailable",
        )
        before = catalog_snapshot(connection)
        password = secrets.token_urlsafe(48)
        parameters = conninfo_to_dict(
            migration_dsn.replace("postgresql+psycopg://", "postgresql://", 1)
        )
        require(
            parameters.get("user") == "marathon_bootstrap"
            and parameters.get("host") == connection.info.host
            and parameters.get("dbname") == connection.info.dbname
            and int(parameters.get("port", 5432)) == connection.info.port,
            "dsn_connection_binding_mismatch",
        )
        parameters.update(user=INITIALIZER, password=password)
        replay_dsn = make_conninfo(**parameters)
        with connection.transaction():
            connection.execute("SET LOCAL createrole_self_grant = ''")
            connection.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                    "CREATEROLE NOREPLICATION NOINHERIT PASSWORD {}"
                ).format(sql.Identifier(INITIALIZER), sql.Literal(password))
            )
            connection.execute(
                sql.SQL("GRANT {} TO {} WITH ADMIN FALSE, INHERIT TRUE, SET TRUE").format(
                    sql.Identifier(SCHEMA_OWNER), sql.Identifier(INITIALIZER)
                )
            )
            connection.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(connection.info.dbname), sql.Identifier(INITIALIZER)
                )
            )
            # Transaction-scoped bridge: the old definer (owner) grants only
            # EXECUTE WITH GRANT OPTION on this one function to the schema owner
            # so the unchanged 0017 GRANT succeeds. Removed after Alembic.
            as_function_owner(
                connection,
                [
                    sql.SQL("GRANT EXECUTE ON FUNCTION {} TO {} WITH GRANT OPTION").format(
                        sql.SQL(FUNCTION), sql.Identifier(SCHEMA_OWNER)
                    )
                ],
            )
            hook("during_setup")
        evidence["setup_committed"] = True
        hook("after_setup")
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "db/migrations"))
        config.attributes.update(migration_dsn=replay_dsn, temporary_initializer=True)
        # The exact approved env performs the transactional DDL + version write.
        # No raw SQL/exceptions emitted even when provider/library logging is noisy.
        migration_engines = set()

        def remember_engine(alembic_connection: Any) -> None:
            migration_engines.add(alembic_connection.engine)

        # The reviewed env disposes its engine on success. On an exception the
        # connection returns to its pool, so explicitly dispose this invocation's
        # engines before checking that only the attended cleanup session remains.
        event.listen(Engine, "engine_connect", remember_engine)
        try:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                command.upgrade(config, TARGET_HEAD)
        finally:
            event.remove(Engine, "engine_connect", remember_engine)
            for migration_engine in migration_engines:
                migration_engine.dispose()
        evidence["migration_committed"] = True
    except BaseException as error:
        failed = True
        if isinstance(error, ValueError) and str(error) == (
            "required_function_grant_authority_unavailable"
        ):
            failure_label = "required_function_grant_authority_unavailable"
    finally:
        if evidence["setup_committed"]:
            cleanup = None
            try:
                # Open one cleanup session before disabling new LOGINs; no migration
                # session survives env.py's engine.dispose(). Never reconnect after.
                cleanup = psycopg.connect(replay_dsn, autocommit=True, connect_timeout=5)
                connection.execute(
                    sql.SQL("ALTER ROLE {} NOLOGIN PASSWORD NULL").format(
                        sql.Identifier(INITIALIZER)
                    )
                )
                evidence["temporary_login_disabled"] = True
                require(
                    connection.execute(
                        "SELECT count(*) FROM pg_stat_activity WHERE usename=%s",
                        (INITIALIZER,),
                    ).fetchone()
                    == (1,),
                    "unexpected_temporary_sessions",
                )
                hook("before_cleanup")
                with cleanup.transaction():
                    cleanup.execute(
                        sql.SQL("REASSIGN OWNED BY {} TO {}").format(
                            sql.Identifier(INITIALIZER), sql.Identifier(SCHEMA_OWNER)
                        )
                    )
                    cleanup.execute(
                        sql.SQL("DROP OWNED BY {} RESTRICT").format(sql.Identifier(INITIALIZER))
                    )
                    hook("during_cleanup")
                cleanup.close()
                cleanup = None
                # CONNECT was granted by bootstrap. The temporary principal cannot
                # revoke that grantor's database ACL entry through DROP OWNED.
                # Revoke only the newly created role's exact grant before DROP ROLE.
                connection.execute(
                    sql.SQL("REVOKE CONNECT ON DATABASE {} FROM {}").format(
                        sql.Identifier(connection.info.dbname), sql.Identifier(INITIALIZER)
                    )
                )
                connection.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(INITIALIZER)))
                evidence["cleanup_completed"] = True
            except BaseException:
                cleanup_failed = True
                # Best-effort fail closed. Lost bootstrap connectivity is an explicit
                # attended recovery state, never a claim that NOLOGIN was guaranteed.
                try:
                    connection.execute(
                        sql.SQL("ALTER ROLE {} NOLOGIN PASSWORD NULL").format(
                            sql.Identifier(INITIALIZER)
                        )
                    )
                    evidence["temporary_login_disabled"] = True
                except BaseException:
                    pass
            finally:
                if cleanup is not None:
                    cleanup.close()
        if evidence["setup_committed"] and before is not None:
            # Independent of temporary-role cleanup: never leave the bridge.
            try:
                hook("before_authority_restore")
                restore_function_authority(connection, before)
                evidence["authority_restored"] = True
            except BaseException:
                authority_failed = True
        if before is not None and not cleanup_failed and not authority_failed:
            try:
                check_after(connection, before, evidence["migration_committed"])
                evidence["catalog_verified"] = True
            except BaseException:
                failed = True
        if locked:
            try:
                connection.execute("SELECT pg_advisory_unlock(731961,16)")
            except BaseException:
                failed = True
    # The bridge is the more sensitive pending state; evidence flags show both.
    if authority_failed:
        raise MigrationFailure("function_authority_restore_pending_inspect_without_retry", evidence)
    if cleanup_failed:
        raise MigrationFailure("migration_cleanup_pending_inspect_without_retry", evidence)
    if failed:
        raise MigrationFailure(failure_label, evidence)
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-root", type=Path, required=True)
    parser.add_argument("--instance-id", choices=TARGETS, required=True)
    parser.add_argument(
        "--execute", action="store_true", help="Always rejected in this preparation version"
    )
    args = parser.parse_args()
    try:
        require(not args.execute, "live_operator_not_ready_inspect_preparation_contract")
        print(json.dumps(prepare(args.release_root, args.instance_id), indent=2, sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, SyntaxError):
        # Never expose source contents, SQL, paths, a database error or credentials.
        print(json.dumps({"migration_preparation_stopped": True, "live_execution_ready": False}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
