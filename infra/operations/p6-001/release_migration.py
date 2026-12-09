"""Combined-release in-place migration 0026 -> 0024 on the reviewed Phase 3 core.

Same engine and transaction boundaries as phase4_migration: a temporary NOINHERIT
initializer, actual Alembic, cleanup and catalog checks. No application or migration
source is changed. This module has no AWS entry point.

Release differences from Phase 4:
- 0027 creates one new NOLOGIN definer, marathon_face_settings.
- 0029 and 0024 transfer new functions to two existing definers
  (marathon_public_directory_resolver, marathon_platform_admin_resolver). The temporary
  initializer receives each for the migration only, as Phase 4 did for the directory
  resolver, and loses it when the role is dropped.
- No migration grants on an existing function owned by another definer, so the core's
  function-owner bridge is not used.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine

ORDER = ["0026", "0027", "0023", "0028", "0029", "0024"]
NEW_ROLES = ("marathon_face_settings",)
DEFINERS = ("marathon_public_directory_resolver", "marathon_platform_admin_resolver")
NEW_TABLES = ("face_enrollment_clearances", "organizer_payouts", "refund_lines")
DEFINER_FUNCTIONS = {
    "marathon.set_event_face_features(uuid,uuid,boolean,boolean,text)": NEW_ROLES[0],
    "marathon.record_face_enrollment_clearances(uuid,uuid,uuid,text)": NEW_ROLES[0],
    "marathon.public_event_prepaid(uuid[])": DEFINERS[0],
    "marathon.admin_get_organizer_balance(uuid,uuid)": DEFINERS[1],
    "marathon.admin_list_organizer_payouts(uuid,uuid)": DEFINERS[1],
    "marathon.admin_record_organizer_payout(uuid,uuid,text,bigint,date,text)": DEFINERS[1],
}
SQLSTATES = {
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
LAST_SQLSTATE = None


def capture_sql_error(context):
    global LAST_SQLSTATE
    if LAST_SQLSTATE is None:
        code = getattr(context.original_exception, "sqlstate", None)
        LAST_SQLSTATE = code if code in SQLSTATES else "DatabaseError"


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


def definer_rows(connection, local_test):
    """Every membership row of each existing definer; hosted RDS has none."""
    rows = connection.execute(
        "SELECT r.rolname,u.rolname,m.admin_option,m.inherit_option,m.set_option FROM pg_a"
        "uth_members m JOIN pg_roles r ON r.oid=m.roleid JOIN pg_roles u ON u.oid=m.member"
        " WHERE r.rolname=ANY(%s) OR u.rolname=ANY(%s) ORDER BY 1,2",
        (list(DEFINERS), list(DEFINERS)),
    ).fetchall()
    # Local PG emulates the RDS master's ADMIN capability with one ADMIN-only row each.
    expected = (
        [(name, "marathon_bootstrap", True, False, False) for name in sorted(DEFINERS)]
        if local_test
        else []
    )
    return [tuple(r) for r in rows] == expected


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
        require(scripts.get_heads() == [ORDER[-1]], "migration_head_binding")
        # Alembic excludes the lower bound: the revisions after live head 0026, in order.
        require(
            [r.revision for r in reversed(list(scripts.iterate_revisions(ORDER[-1], ORDER[0])))]
            == ORDER[1:],
            "migration_graph_binding",
        )

    core.SOURCE_HEAD, core.TARGET_HEAD = ORDER[0], ORDER[-1]
    core.prepare = prepare
    # No function-owner bridge: nothing in 0027..0024 grants another definer's function.
    # The core's own snapshot still records assert_platform_admin's owner and ACL, which
    # must be unchanged afterwards.
    core.function_authority_available = lambda connection, local_test=False: True
    # The core calls this once in setup with its bridge GRANT, and restores afterwards.
    core.as_function_owner = lambda connection, statements: None
    # With no bridge, the core still reports authority_restored=true: it means "no
    # function-owner bridge remains", which holds trivially here.
    core.restore_function_authority = lambda connection, before: None
    # The core refuses to start if this role already exists: name the new definer.
    core.DELETION_AUTHORITY = NEW_ROLES[0]

    def check_after(connection, before, committed):
        after = core.catalog_snapshot(connection)
        if not committed:
            require(after == before, "rollback_catalog_mismatch")
            require(
                connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
                == [(ORDER[0],)],
                "rollback_head_mismatch",
            )
            return
        require(after["members"] == before["members"], "membership_cleanup_mismatch")
        require(after["function_owner"] == before["function_owner"], "old_function_changed")
        require(after["function_acl"] == before["function_acl"], "old_function_acl_changed")
        require(all(r in after["roles"] for r in before["roles"]), "existing_role_changed")
        extra = [tuple(r) for r in after["roles"] if r not in before["roles"]]
        require(
            extra == [(NEW_ROLES[0], False, True, False, False, False, False, False)],
            "unexpected_new_roles",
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
            == [(ORDER[-1],)],
            "migration_head_mismatch",
        )
        tables = connection.execute(
            "SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,pg_get_userbyid(c.relown"
            "er) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname="
            "'marathon' AND c.relkind='r' AND c.relname=ANY(%s) ORDER BY 1",
            (list(NEW_TABLES),),
        ).fetchall()
        require(
            [tuple(r) for r in tables]
            == [(name, True, True, "marathon_schema_owner") for name in NEW_TABLES],
            "new_table_rls_ownership",
        )
        # Catalog only: bootstrap has no USAGE on the schema, so no ::regprocedure cast.
        # True means SECURITY DEFINER and no EXECUTE for PUBLIC.
        functions = {
            "marathon." + name + "(" + arguments.replace(" ", "") + ")": (owner, definer)
            for name, arguments, owner, definer in connection.execute(
                "SELECT p.proname,oidvectortypes(p.proargtypes),pg_get_userbyid(p.proowner),p"
                ".prosecdef AND NOT EXISTS(SELECT 1 FROM aclexplode(COALESCE(p.proacl,acldef"
                "ault('f',p.proowner))) a WHERE a.grantee=0) FROM pg_proc p JOIN pg_namespace"
                " n ON n.oid=p.pronamespace WHERE n.nspname='marathon'"
            ).fetchall()
        }
        require(
            all(functions.get(f) == (o, True) for f, o in DEFINER_FUNCTIONS.items()),
            "definer_function_owner",
        )
        require(
            connection.execute(
                "SELECT count(*) FROM pg_auth_members m WHERE m.roleid=%s::regrole OR m.member"
                "=%s::regrole",
                (NEW_ROLES[0], NEW_ROLES[0]),
            ).fetchone()
            == (0,),
            "new_definer_membership",
        )

    core.check_after = check_after
    return core


def migrate(core, connection, root, dsn, inventory_hash, *, local_test=False, failure_hook=None):
    """Preflight the definer authorities, then reuse the reviewed setup/Alembic/cleanup."""
    from psycopg import sql

    global LAST_SQLSTATE
    LAST_SQLSTATE = None

    core = configure(core, root, inventory_hash)
    require(
        connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname=ANY(%s)", (list(NEW_ROLES),)
        ).fetchone()
        is None,
        "preexisting_release_roles",
    )
    for name in DEFINERS:
        require(
            connection.execute(
                "SELECT rolcanlogin,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb,rolreplica"
                "tion FROM pg_roles WHERE rolname=%s",
                (name,),
            ).fetchone()
            == (False, False, False, False, False, False),
            "unsafe_existing_definer",
        )
        require(
            connection.execute(
                "SELECT pg_has_role(session_user,%s,'MEMBER WITH ADMIN OPTION'),NOT pg_has_ro"
                "le(session_user,%s,'SET'),NOT pg_has_role(session_user,%s,'USAGE')",
                (name, name, name),
            ).fetchone()
            == (True, True, True),
            "definer_authority_required",
        )
    require(definer_rows(connection, local_test), "unexpected_definer_membership")

    def hook(phase):
        if phase == "during_setup":
            for name in DEFINERS:
                connection.execute(
                    sql.SQL(
                        "GRANT {} TO marathon_initializer WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
                    ).format(sql.Identifier(name))
                )
        if failure_hook:
            failure_hook(phase)

    def definer_connection(conn):
        require(
            conn.exec_driver_sql("SELECT session_user").scalar() == "marathon_initializer",
            "temporary_engine_binding",
        )
        for name in DEFINERS:
            # Fixed lower-case role names only; no quoting needed or allowed.
            require(re.fullmatch(r"marathon_[a-z_]+", name), "definer_name")
            conn.exec_driver_sql(
                f"GRANT {name} TO marathon_initializer WITH ADMIN FALSE, INHERIT TRUE, SET TRUE"
            )
        conn.commit()

    event.listen(Engine, "engine_connect", definer_connection)
    event.listen(Engine, "handle_error", capture_sql_error)
    try:
        return core.migrate_existing(
            connection, root, dsn, local_test=local_test, failure_hook=hook
        )
    finally:
        event.remove(Engine, "engine_connect", definer_connection)
        event.remove(Engine, "handle_error", capture_sql_error)
