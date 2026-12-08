"""Phase 4 extension of the immutable image's reviewed Phase 3 migration core.

No application or migration source is changed. This module has no AWS entry point.
The private launcher supplies the pinned release/core and attended connection.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine

OWNER = "marathon_bib_matching"
DIRECTORY = "marathon_public_directory_resolver"
NEW_ROLES = ("marathon_participant_rate_limiter", "marathon_face_retention", "marathon_face_search")
FUNCTION = "marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric)"
ORDER = ["0017", "0018", "0021", "0020", "0019", "0022", "0026"]
LAST_SQLSTATE = None


def capture_sql_error(context):
    global LAST_SQLSTATE
    if LAST_SQLSTATE is None:
        code = getattr(context.original_exception, "sqlstate", None)
        LAST_SQLSTATE = (
            code
            if code
            in {
                "42501",
                "23505",
                "40001",
                "40P01",
                "55P03",
                "08006",
                "08001",
                "57P01",
                "42703",
                "42P01",
            }
            else "DatabaseError"
        )


def require(value, label):
    if not value:
        raise ValueError(label)


def inventory(root: Path):
    paths = sorted(
        p
        for p in (root / "db/migrations").rglob("*")
        if p.is_file() and p.suffix in {".sql", ".py"} and "__pycache__" not in p.parts
    )
    paths += [root / "alembic.ini", root / "docs/database/baseline-sha256.json"]
    values = {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
    }
    return hashlib.sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def configure(core, root, expected_inventory):
    """Adapt only the old core's release contract; retain its failure/cleanup engine."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from marathon_api.initialize_hosted import verify_bootstrap_sources, verify_release

    root = root.resolve()

    def prepare(release_root, target):
        require(release_root.resolve() == root, "release_root_binding")
        require(inventory(root) == expected_inventory, "release_inventory_binding")
        verify_release(root)
        verify_bootstrap_sources(root)
        cfg = Config(str(root / "alembic.ini"))
        cfg.set_main_option("script_location", str(root / "db/migrations"))
        scripts = ScriptDirectory.from_config(cfg)
        require(
            [r.revision for r in reversed(list(scripts.iterate_revisions("0026", "0017")))]
            == ORDER[1:],
            "migration_graph_binding",
        )

    core.SOURCE_HEAD, core.TARGET_HEAD = ORDER[0], ORDER[-1]
    core.FUNCTION_OWNER, core.FUNCTION = OWNER, FUNCTION
    core.DELETION_AUTHORITY = NEW_ROLES[-1]
    core.FUNCTION_OID = (
        "SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid=p.prona"
        "mespace WHERE n.nspname='marathon' AND p.proname='contribute_pho"
        "to_match' AND p.proargtypes='2950 2950 2950 25 2950 2950 2950 17"
        "00'::oidvector"
    )
    core.BASELINE_FUNCTION_ACL = [
        (OWNER, OWNER, "EXECUTE", False),
        ("marathon_worker_role", OWNER, "EXECUTE", False),
    ]
    core.BASELINE_FUNCTION_ACL.sort()
    core.MIGRATED_FUNCTION_ACL = sorted(
        core.BASELINE_FUNCTION_ACL + [(NEW_ROLES[-1], OWNER, "EXECUTE", False)]
    )
    core.prepare = prepare
    old_check = core.check_after

    def check_after(connection, before, committed):
        if not committed:
            return old_check(connection, before, False)
        after = core.catalog_snapshot(connection)
        require(after["members"] == before["members"], "membership_cleanup_mismatch")
        require(after["function_owner"] == before["function_owner"], "old_function_changed")
        require(after["function_acl"] == core.MIGRATED_FUNCTION_ACL, "function_acl_mismatch")
        require(all(r in after["roles"] for r in before["roles"]), "existing_role_changed")
        extra = [r for r in after["roles"] if r not in before["roles"]]
        require(sorted(r[0] for r in extra) == sorted(NEW_ROLES), "unexpected_new_roles")
        require(
            all(not any((r[1], r[3], r[4], r[5], r[6], r[7])) for r in extra), "unsafe_new_role"
        )
        require(
            all(r in after["relations"] for r in before["relations"]),
            "existing_ownership_rls_changed",
        )
        require(
            all(r in after["policies"] for r in before["policies"]), "existing_rls_policy_changed"
        )
        require(
            connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
            == [("0026",)],
            "migration_head_mismatch",
        )
        tables = connection.execute(
            "SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,pg_get_u"
            "serbyid(c.relowner) FROM pg_class c JOIN pg_namespace n ON n.oid"
            "=c.relnamespace WHERE n.nspname='marathon' AND c.relkind='r'"
        ).fetchall()
        new_tables = [
            r
            for r in tables
            if not any(b[1] == r[0] and b[0] == "marathon" for b in before["relations"])
        ]
        require(
            len(new_tables) == 8
            and all(r[1:] == (True, True, "marathon_schema_owner") for r in new_tables),
            "new_table_rls_ownership",
        )

    core.check_after = check_after
    return core


def migrate(core, connection, root, dsn, inventory_hash, *, local_test=False, failure_hook=None):
    """Preflight new authorities, then reuse the reviewed setup/Alembic/cleanup engine."""
    from psycopg import sql

    global LAST_SQLSTATE
    LAST_SQLSTATE = None

    core = configure(core, root, inventory_hash)
    require(
        connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname=ANY(%s)", (list(NEW_ROLES),)
        ).fetchone()
        is None,
        "preexisting_phase4_roles",
    )
    require(
        connection.execute(
            (
                "SELECT pg_has_role(session_user,%s,'MEMBER WITH ADMIN OPTION'),N"
                "OT pg_has_role(session_user,%s,'SET'),NOT pg_has_role(session_us"
                "er,%s,'USAGE')"
            ),
            (DIRECTORY, DIRECTORY, DIRECTORY),
        ).fetchone()
        == (True, True, True),
        "directory_authority_required",
    )
    rows = connection.execute(
        (
            "SELECT r.rolname,u.rolname,m.admin_option,m.inherit_option,m.set"
            "_option FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.roleid"
            " JOIN pg_roles u ON u.oid=m.member WHERE r.rolname=%s OR u.rolna"
            "me=%s"
        ),
        (DIRECTORY, DIRECTORY),
    ).fetchall()
    require(
        rows == ([(DIRECTORY, "marathon_bootstrap", True, False, False)] if local_test else []),
        "unexpected_directory_membership",
    )

    def hook(phase):
        if phase == "during_setup":
            connection.execute(
                sql.SQL(
                    "GRANT {} TO marathon_initializer WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
                ).format(sql.Identifier(DIRECTORY))
            )
        if failure_hook:
            failure_hook(phase)

    def directory_connection(conn):
        require(
            conn.exec_driver_sql("SELECT session_user").scalar() == "marathon_initializer",
            "temporary_engine_binding",
        )
        conn.exec_driver_sql(
            "GRANT marathon_public_directory_resolver TO marathon_initializer"
            " WITH ADMIN FALSE, INHERIT TRUE, SET TRUE"
        )
        conn.commit()

    event.listen(Engine, "engine_connect", directory_connection)
    event.listen(Engine, "handle_error", capture_sql_error)
    try:
        return core.migrate_existing(
            connection, root, dsn, local_test=local_test, failure_hook=hook
        )
    finally:
        event.remove(Engine, "engine_connect", directory_connection)
        event.remove(Engine, "handle_error", capture_sql_error)
