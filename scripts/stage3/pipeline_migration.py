"""P6-002 part 2: forward-only migrations from the live head to the image head.

The general form of the reviewed release operator (infra/operations/p6-001/release_migration.py):
the same Phase 3 core engine (migrate_0017.py: a temporary NOINHERIT initializer, actual
Alembic in one transaction, cleanup and catalog checks), with the release-specific constants
replaced by one reviewed spec per migration, db/migrations/specs/<revision>.json:

    {"revision": "0030",
     "newRoles": ["marathon_x"],                 # new NOLOGIN definers the migration creates
     "definers": ["marathon_platform_admin_resolver"],  # existing definers that get objects
     "newTables": ["x_rows"],                    # new marathon tables: forced RLS, schema owner
     "definerFunctions": {"marathon.f(uuid)": "marathon_x"}}  # SECURITY DEFINER, no PUBLIC

Every pending revision needs a spec, and the history must be linear. A migration that needs
the core's function-owner bridge (granting another definer's existing function) is not
supported here and stays an attended release. This module has no AWS entry point.

Unlike the release operator there is no inventory hash of the migration files: the image is
the binding (the private task runs only the files in its own image, pinned by digest). After
the commit, the new tables and SECURITY DEFINER functions must be exactly those in the specs.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine

SPEC_KEYS = {"revision", "newRoles", "definers", "newTables", "definerFunctions"}
ROLE = re.compile(r"marathon_[a-z_]{1,50}")
TABLE = re.compile(r"[a-z][a-z0-9_]{0,62}")
FUNCTION = re.compile(r"marathon\.[a-z][a-z0-9_]{0,62}\([a-z0-9_,\[\]]*\)")
# Used only for the core's "must not exist before" check when no new role is created.
ABSENT_ROLE = "marathon_pipeline_migration_absent"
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


def require(value, label):
    if not value:
        raise ValueError(label)


def capture_sql_error(context):
    global LAST_SQLSTATE
    if LAST_SQLSTATE is None:
        code = getattr(context.original_exception, "sqlstate", None)
        LAST_SQLSTATE = code if code in SQLSTATES else "DatabaseError"


def scripts(root: Path):
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "db/migrations"))
    return ScriptDirectory.from_config(cfg)


def pending(root: Path, live_head: str) -> list[str]:
    """Revisions after live_head up to the single image head, oldest first."""
    script = scripts(root)
    heads = script.get_heads()
    require(len(heads) == 1, "single_migration_head_required")
    require(re.fullmatch(r"[0-9]{4}", live_head or ""), "live_head_format")
    if heads[0] == live_head:
        return []
    order = [r.revision for r in reversed(list(script.iterate_revisions(heads[0], live_head)))]
    # iterate_revisions raises if live_head is not an ancestor; check the chain is linear.
    for revision in order:
        require(len(script.get_revision(revision)._all_down_revisions) == 1, "linear_history")
    require(order and order[-1] == heads[0], "migration_graph_binding")
    return order


def load_spec(root: Path, revision: str) -> dict:
    path = root / "db/migrations/specs" / f"{revision}.json"
    require(path.is_file(), "migration_spec_missing")
    spec = json.loads(path.read_text("utf-8"))
    require(isinstance(spec, dict) and set(spec) == SPEC_KEYS, "migration_spec_fields")
    require(spec["revision"] == revision, "migration_spec_revision")
    for key in ("newRoles", "definers"):
        require(
            isinstance(spec[key], list)
            and len(set(spec[key])) == len(spec[key])
            and all(isinstance(v, str) and ROLE.fullmatch(v) for v in spec[key]),
            "migration_spec_roles",
        )
    require(
        isinstance(spec["newTables"], list)
        and len(set(spec["newTables"])) == len(spec["newTables"])
        and all(isinstance(v, str) and TABLE.fullmatch(v) for v in spec["newTables"]),
        "migration_spec_tables",
    )
    functions = spec["definerFunctions"]
    require(
        isinstance(functions, dict)
        and all(
            FUNCTION.fullmatch(f) and o in spec["newRoles"] + spec["definers"]
            for f, o in functions.items()
        ),
        "migration_spec_functions",
    )
    require(not set(spec["newRoles"]) & set(spec["definers"]), "migration_spec_role_overlap")
    return spec


def combined(root: Path, order: list[str]) -> dict:
    """One plan for all pending revisions; a role is new in at most one of them."""
    plan = {"newRoles": [], "definers": [], "newTables": [], "definerFunctions": {}}
    for revision in order:
        spec = load_spec(root, revision)
        require(not set(spec["newRoles"]) & set(plan["newRoles"]), "migration_spec_role_twice")
        require(not set(spec["newTables"]) & set(plan["newTables"]), "migration_spec_table_twice")
        plan["newRoles"] += spec["newRoles"]
        plan["newTables"] += spec["newTables"]
        plan["definers"] += [d for d in spec["definers"] if d not in plan["definers"]]
        repeated = set(spec["definerFunctions"]) & set(plan["definerFunctions"])
        require(not repeated, "migration_spec_function_twice")
        plan["definerFunctions"].update(spec["definerFunctions"])
    # A role created by an earlier pending revision is "new" here, not an existing definer.
    plan["definers"] = [d for d in plan["definers"] if d not in plan["newRoles"]]
    return plan


def definer_rows(connection, definers, local_test):
    """Every membership row of each existing definer; hosted RDS has none."""
    rows = connection.execute(
        "SELECT r.rolname,u.rolname,m.admin_option,m.inherit_option,m.set_option FROM pg_a"
        "uth_members m JOIN pg_roles r ON r.oid=m.roleid JOIN pg_roles u ON u.oid=m.member"
        " WHERE r.rolname=ANY(%s) OR u.rolname=ANY(%s) ORDER BY 1,2",
        (list(definers), list(definers)),
    ).fetchall()
    # Local PG emulates the RDS master's ADMIN capability with one ADMIN-only row each.
    expected = (
        [(name, "marathon_bootstrap", True, False, False) for name in sorted(definers)]
        if local_test
        else []
    )
    return [tuple(r) for r in rows] == expected


RELATIONS = (
    "SELECT n.nspname||'.'||c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace"
    " WHERE n.nspname IN ('marathon','public') AND c.relkind IN ('r','p','v','m','f')"
)
DEFINER_FUNCTIONS = (
    "SELECT 'marathon.'||p.proname||'('||replace(oidvectortypes(p.proargtypes),' ','')||')'"
    " FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace"
    " WHERE n.nspname='marathon' AND p.prosecdef"
)


def names(connection, query):
    return {row[0] for row in connection.execute(query).fetchall()}


def configure(core, root, live_head, order, plan, existing=None):
    """Adapt only the core's release contract; keep its failure/cleanup engine."""
    from marathon_api.initialize_hosted import verify_bootstrap_sources, verify_release

    root = root.resolve()

    def prepare(release_root, target):
        require(release_root.resolve() == root, "release_root_binding")
        verify_release(root)
        verify_bootstrap_sources(root)
        require(pending(root, live_head) == order, "migration_graph_binding")

    core.SOURCE_HEAD, core.TARGET_HEAD = live_head, order[-1]
    core.prepare = prepare
    # No function-owner bridge (see the module docstring).
    core.function_authority_available = lambda connection, local_test=False: True
    core.as_function_owner = lambda connection, statements: None
    core.restore_function_authority = lambda connection, before: None
    # The core refuses to start if this role already exists.
    core.DELETION_AUTHORITY = plan["newRoles"][0] if plan["newRoles"] else ABSENT_ROLE
    new_roles = plan["newRoles"]

    def check_after(connection, before, committed):
        after = core.catalog_snapshot(connection)
        version = connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
        if not committed:
            require(after == before, "rollback_catalog_mismatch")
            require(version == [(live_head,)], "rollback_head_mismatch")
            return
        require(after["members"] == before["members"], "membership_cleanup_mismatch")
        require(after["function_owner"] == before["function_owner"], "old_function_changed")
        require(after["function_acl"] == before["function_acl"], "old_function_acl_changed")
        require(all(r in after["roles"] for r in before["roles"]), "existing_role_changed")
        extra = sorted(tuple(r) for r in after["roles"] if r not in before["roles"])
        require(
            extra
            == [
                (name, False, True, False, False, False, False, False) for name in sorted(new_roles)
            ],
            "unexpected_new_roles",
        )
        require(
            all(r in after["relations"] for r in before["relations"]),
            "existing_ownership_rls_changed",
        )
        require(
            all(r in after["policies"] for r in before["policies"]), "existing_rls_policy_changed"
        )
        require(version == [(order[-1],)], "migration_head_mismatch")
        tables = connection.execute(
            "SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,pg_get_userbyid(c.relown"
            "er) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname="
            "'marathon' AND c.relkind='r' AND c.relname=ANY(%s) ORDER BY 1",
            (plan["newTables"],),
        ).fetchall()
        require(
            [tuple(r) for r in tables]
            == [(name, True, True, "marathon_schema_owner") for name in sorted(plan["newTables"])],
            "new_table_rls_ownership",
        )
        # Catalog only: bootstrap has no USAGE on the schema. True means SECURITY DEFINER
        # and no EXECUTE for PUBLIC.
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
            all(functions.get(f) == (o, True) for f, o in plan["definerFunctions"].items()),
            "definer_function_owner",
        )
        # Exactly the spec: no other new table, view or SECURITY DEFINER function.
        if existing is not None:
            require(
                names(connection, RELATIONS) - existing["relations"]
                == {"marathon." + t for t in plan["newTables"]},
                "unexpected_new_relations",
            )
            require(
                names(connection, DEFINER_FUNCTIONS) - existing["functions"]
                == set(plan["definerFunctions"]),
                "unexpected_new_definer_functions",
            )
        if new_roles:
            require(
                connection.execute(
                    "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.roleid"
                    " JOIN pg_roles u ON u.oid=m.member WHERE r.rolname=ANY(%s)"
                    " OR u.rolname=ANY(%s)",
                    (new_roles, new_roles),
                ).fetchone()
                == (0,),
                "new_definer_membership",
            )

    core.check_after = check_after
    return core


def live_head(connection) -> str:
    rows = connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
    require(len(rows) == 1, "live_head_required")
    return str(rows[0][0])


def migrate(core, connection, root, dsn, *, local_test=False, failure_hook=None):
    """Plan from the live head, preflight the definer authorities, then reuse the core.

    Returns the core's evidence plus the revisions applied; no pending revision is a
    successful no-op that changes nothing."""
    from psycopg import sql

    global LAST_SQLSTATE
    LAST_SQLSTATE = None
    root = Path(root)
    head = live_head(connection)
    order = pending(root, head)
    if not order:
        return {"fromRevision": head, "toRevision": head, "applied": []}
    plan = combined(root, order)
    definers = plan["definers"]
    existing = {
        "relations": names(connection, RELATIONS),
        "functions": names(connection, DEFINER_FUNCTIONS),
    }
    core = configure(core, root, head, order, plan, existing)
    if plan["newRoles"]:
        require(
            connection.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=ANY(%s)", (plan["newRoles"],)
            ).fetchone()
            is None,
            "preexisting_release_roles",
        )
    for name in definers:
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
    require(definer_rows(connection, definers, local_test), "unexpected_definer_membership")

    def hook(phase):
        if phase == "during_setup":
            for name in definers:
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
        for name in definers:
            # Spec role names match ROLE: fixed lower-case identifiers, no quoting needed.
            require(ROLE.fullmatch(name), "definer_name")
            conn.exec_driver_sql(
                f"GRANT {name} TO marathon_initializer WITH ADMIN FALSE, INHERIT TRUE, SET TRUE"
            )
        conn.commit()

    if definers:
        event.listen(Engine, "engine_connect", definer_connection)
    event.listen(Engine, "handle_error", capture_sql_error)
    try:
        evidence = core.migrate_existing(
            connection, root, dsn, local_test=local_test, failure_hook=hook
        )
    finally:
        if definers:
            event.remove(Engine, "engine_connect", definer_connection)
        event.remove(Engine, "handle_error", capture_sql_error)
    return {**evidence, "fromRevision": head, "toRevision": order[-1], "applied": order}
