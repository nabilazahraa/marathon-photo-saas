"""Authenticated LOGIN admission, through real PostgreSQL startup options (F1)."""

import os
import re
import secrets
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr
from sqlalchemy import URL, text
from sqlalchemy.engine import make_url

from marathon_api import database as database_module
from marathon_api.database import (
    RUNTIME_SEARCH_PATH,
    Database,
    catalog_first,
    check_role,
    make_engine,
)
from marathon_api.main import create_app


@pytest.fixture
def principals(settings):
    parts = conninfo_to_dict(os.environ["MARATHON_TEST_DSN"])
    assert parts["dbname"].startswith("marathon_photo_test_")
    assert parts["host"] in {"127.0.0.1", "localhost", "db"}
    roles = []
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"], autocommit=True) as admin:
        owner = admin.execute("SELECT session_user").fetchone()[0]

        def create(group=None, attributes="", options=""):
            name = "mp_principal_" + uuid4().hex[:12]
            password = secrets.token_urlsafe(32)
            admin.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} " + attributes).format(
                    sql.Identifier(name), sql.Literal(password)
                )
            )
            roles.append(name)
            if group:
                admin.execute(
                    sql.SQL("GRANT {} TO {}").format(sql.Identifier(group), sql.Identifier(name))
                )
            url = URL.create(
                "postgresql+psycopg",
                username=name,
                password=password,
                host=parts["host"],
                port=int(parts["port"]),
                database=parts["dbname"],
                query={"options": options} if options else {},
            ).render_as_string(hide_password=False)
            return name, url

        try:
            yield admin, create
        finally:
            admin.execute(
                sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                    sql.Identifier(parts["dbname"]), sql.Identifier(owner)
                )
            )
            for name in reversed(roles):
                admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)))
                admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))


@pytest.mark.parametrize("component", ["app", "identity", "public"])
def test_superuser_masked_by_startup_role_is_rejected(settings, principals, component):
    _, create = principals
    group = f"marathon_{component}_role"
    _, url = create(group, "SUPERUSER", f"-c role={group}")
    engine = make_engine(url)
    try:
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT current_user")) == group
            assert (
                conn.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
                is False
            )
            conn.execute(text("SET ROLE NONE"))
            assert (
                conn.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
                is True
            )
        with pytest.raises(RuntimeError, match="Unsafe database principal"):
            check_role(engine, group)
        db = Database(settings.model_copy(update={f"{component}_dsn": SecretStr(url)}))
        try:
            with pytest.raises(RuntimeError):
                db.verify()
        finally:
            db.close()
        with (
            pytest.raises(RuntimeError),
            TestClient(
                create_app(settings.model_copy(update={f"{component}_dsn": SecretStr(url)}))
            ),
        ):
            pytest.fail("Unsafe LOGIN must prevent application startup")
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "attribute", ["SUPERUSER", "BYPASSRLS", "CREATEROLE", "CREATEDB", "REPLICATION"]
)
@pytest.mark.parametrize("startup_role", [False, True])
def test_unsafe_login_attributes(principals, attribute, startup_role):
    _, create = principals
    group = "marathon_app_role"
    _, url = create(group, attribute, f"-c role={group}" if startup_role else "")
    engine = make_engine(url)
    try:
        with pytest.raises(RuntimeError, match="Unsafe database principal"):
            check_role(engine, group)
    finally:
        engine.dispose()


@pytest.mark.parametrize("relationship", ["direct", "indirect", "noinherit", "set-false", "admin"])
def test_unauthorized_membership_edges(principals, relationship):
    admin, create = principals
    name, url = create("marathon_app_role", options="-c role=marathon_app_role")
    if relationship == "admin":
        statement = sql.SQL("GRANT marathon_app_role TO {} WITH ADMIN OPTION").format(
            sql.Identifier(name)
        )
    else:
        extra, _ = create()
        if relationship == "indirect":
            middle, _ = create()
            admin.execute(
                sql.SQL("GRANT {} TO {}").format(sql.Identifier(extra), sql.Identifier(middle))
            )
            extra = middle
        option = {"noinherit": " WITH INHERIT FALSE", "set-false": " WITH SET FALSE"}.get(
            relationship, ""
        )
        statement = sql.SQL("GRANT {} TO {}" + option).format(
            sql.Identifier(extra), sql.Identifier(name)
        )
    admin.execute(statement)
    engine = make_engine(url)
    try:
        with pytest.raises(RuntimeError):
            check_role(engine, "marathon_app_role")
    finally:
        engine.dispose()


@pytest.mark.parametrize("ownership", ["table", "function", "database"])
def test_ownership_is_rejected_even_when_masked(principals, ownership):
    admin, create = principals
    name, url = create("marathon_app_role", options="-c role=marathon_app_role")
    if ownership == "database":
        dbname = admin.execute("SELECT current_database()").fetchone()[0]
        statement = sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
            sql.Identifier(dbname), sql.Identifier(name)
        )
    elif ownership == "table":
        admin.execute("CREATE TABLE marathon.principal_ownership_probe (id integer)")
        statement = sql.SQL("ALTER TABLE marathon.principal_ownership_probe OWNER TO {}").format(
            sql.Identifier(name)
        )
    else:
        admin.execute(
            "CREATE FUNCTION marathon.principal_ownership_probe() "
            "RETURNS int LANGUAGE sql AS 'SELECT 1'"
        )
        statement = sql.SQL(
            "ALTER FUNCTION marathon.principal_ownership_probe() OWNER TO {}"
        ).format(sql.Identifier(name))
    # New owners require CREATE for ownership transfer; this is only a generated test LOGIN.
    admin.execute(sql.SQL("GRANT CREATE ON SCHEMA marathon TO {}").format(sql.Identifier(name)))
    admin.execute(statement)
    engine = make_engine(url)
    try:
        with pytest.raises(RuntimeError, match="owner credentials"):
            check_role(engine, "marathon_app_role")
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "options", ["", "-c application_name=p2018 -c statement_timeout=15000", "-c role={group}"]
)
def test_separate_least_privilege_credentials_and_legitimate_options(settings, options):
    updates = {}
    names = set()
    for component in ("app", "identity", "public"):
        source = getattr(settings, f"{component}_dsn").get_secret_value()
        url = make_url(source)
        names.add(url.username)
        updates[f"{component}_dsn"] = SecretStr(
            url.update_query_dict(
                {"options": options.format(group=f"marathon_{component}_role")}
            ).render_as_string(hide_password=False)
        )
    assert len(names) == 3
    db = Database(settings.model_copy(update=updates))
    try:
        db.verify()
        for engine, group in (
            (db.app, "marathon_app_role"),
            (db.identity, "marathon_identity_role"),
            (db.public, "marathon_public_role"),
        ):
            with engine.connect() as conn:
                conn.execute(text("SET ROLE NONE"))
                assert (
                    conn.scalar(
                        text(
                            "SELECT rolsuper OR rolbypassrls FROM pg_roles "
                            "WHERE rolname=current_user"
                        )
                    )
                    is False
                )
            check_role(engine, group)
    finally:
        db.close()


@pytest.mark.parametrize(
    "attribute", ["LOGIN", "SUPERUSER", "BYPASSRLS", "CREATEROLE", "CREATEDB", "REPLICATION"]
)
def test_scoped_group_must_be_safe_and_nologin(principals, attribute):
    admin, create = principals
    group, _ = create()
    attributes = "LOGIN" if attribute == "LOGIN" else "NOLOGIN " + attribute
    admin.execute(sql.SQL("ALTER ROLE {} " + attributes).format(sql.Identifier(group)))
    admin.execute(sql.SQL("GRANT USAGE ON SCHEMA marathon TO {}").format(sql.Identifier(group)))
    _, url = create(group)
    engine = make_engine(url)
    try:
        with pytest.raises(RuntimeError, match="Unsafe database principal attributes"):
            check_role(engine, group)
    finally:
        engine.dispose()


def test_noinherit_login_with_explicit_scoped_startup_role_remains_supported(principals):
    _, create = principals
    _, url = create("marathon_app_role", "NOINHERIT", "-c role=marathon_app_role")
    engine = make_engine(url)
    try:
        check_role(engine, "marathon_app_role")
    finally:
        engine.dispose()


def test_startup_search_path_cannot_shadow_role_catalog(principals, monkeypatch):
    # Bypass the configured-path admission check to prove catalog reads stay qualified.
    monkeypatch.setattr(database_module, "catalog_first", lambda path: True)
    admin, create = principals
    name, url = create("marathon_app_role", "SUPERUSER")
    admin.execute(
        sql.SQL("CREATE SCHEMA {} AUTHORIZATION {}").format(
            sql.Identifier(name), sql.Identifier(name)
        )
    )
    admin.execute(
        sql.SQL(
            "CREATE VIEW {}.pg_roles AS SELECT oid, rolname, false AS rolsuper, "
            "false AS rolbypassrls, false AS rolcreaterole, false AS rolcreatedb, "
            "false AS rolreplication, rolcanlogin FROM pg_catalog.pg_roles"
        ).format(sql.Identifier(name))
    )
    admin.execute(
        sql.SQL("ALTER VIEW {}.pg_roles OWNER TO {}").format(
            sql.Identifier(name), sql.Identifier(name)
        )
    )
    engine = make_engine(
        make_url(url)
        .update_query_dict({"options": f"-c search_path={name},pg_catalog"})
        .render_as_string(hide_password=False)
    )
    try:
        with pytest.raises(RuntimeError, match="Unsafe database principal"):
            check_role(engine, "marathon_app_role")
    finally:
        engine.dispose()


# R1: functions and operators, not only catalog relations, resolve through search_path.
# A schema listed before pg_catalog wins exact-signature lookups. Verification pins
# pg_catalog per transaction and make_engine pins every connection catalog-first.
SHADOWED_FUNCTIONS = (
    ("has_function_privilege", "name, text, text", "boolean"),
    ("has_table_privilege", "name, text, text", "boolean"),
    ("has_any_column_privilege", "name, text, text", "boolean"),
    ("has_schema_privilege", "name, text, text", "boolean"),
    ("to_regprocedure", "text", "regprocedure"),
    ("current_database", "", "name"),
    ("current_schema", "", "name"),
    ("set_config", "text, text, boolean", "text"),
)
SHADOWED_OPERATORS = (
    ("=", "name", "name"),
    ("<>", "name", "name"),
    ("=", "name", "text"),
    ("=", "text", "text"),
    ("=", "oid", "oid"),
    ("<>", "oid", "oid"),
)


@pytest.fixture
def shadow_schema(principals):
    admin, _ = principals
    name = "mp_shadow_" + uuid4().hex[:12]
    admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
    admin.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO PUBLIC").format(sql.Identifier(name)))
    try:
        yield name
    finally:
        admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


def _with_search_path(dsn: str, path: str) -> str:
    return (
        make_url(dsn)
        .update_query_dict({"options": f"-c search_path={path}"})
        .render_as_string(hide_password=False)
    )


def _raw_scalar(dsn: str, statement: str, params=()):
    """Query without make_engine's pin, to prove a shadow is live for a credential."""
    url = make_url(dsn)
    with psycopg.connect(
        host=url.host,
        port=url.port,
        dbname=url.database,
        user=url.username,
        password=url.password,
        options=url.query.get("options", ""),
    ) as conn:
        return conn.execute(statement, params).fetchone()[0]


def _install_traps(admin, schema):
    # Fixed test-only identifiers/types; the schema name is quoted as an identifier.
    trap = (
        "CREATE FUNCTION {schema}.{name}({args}) RETURNS {returns} LANGUAGE plpgsql "
        "AS $$BEGIN RAISE EXCEPTION 'shadowed catalog resolution'; END$$"
    )
    schema_id = sql.Identifier(schema)
    for name, args, returns in SHADOWED_FUNCTIONS:
        admin.execute(
            sql.SQL(trap).format(
                schema=schema_id,
                name=sql.Identifier(name),
                args=sql.SQL(args),
                returns=sql.SQL(returns),
            )
        )
    for index, (operator, left, right) in enumerate(SHADOWED_OPERATORS):
        function = sql.Identifier(f"trap_operator_{index}")
        admin.execute(
            sql.SQL(trap).format(
                schema=schema_id,
                name=function,
                args=sql.SQL(f"{left}, {right}"),
                returns=sql.SQL("boolean"),
            )
        )
        admin.execute(
            sql.SQL("CREATE OPERATOR {}.{} (LEFTARG={}, RIGHTARG={}, FUNCTION={}.{})").format(
                schema_id,
                sql.SQL(operator),
                sql.SQL(left),
                sql.SQL(right),
                schema_id,
                function,
            )
        )


def test_verifier_and_pooled_connections_never_resolve_through_search_path(
    settings, principals, shadow_schema, monkeypatch
):
    """Every shadowable lookup raises if reached, from the very first connection.

    Traps exist before any engine connects, so SQLAlchemy's first-connect dialect
    setup is covered too. The configured-path admission check would reject this path;
    bypass it so the pinned connections and verification queries are exercised.
    """
    monkeypatch.setattr(database_module, "catalog_first", lambda path: True)
    admin, _ = principals
    _install_traps(admin, shadow_schema)
    path = f"{shadow_schema},pg_catalog,marathon"
    updates = {
        f"{component}_dsn": SecretStr(
            _with_search_path(getattr(settings, f"{component}_dsn").get_secret_value(), path)
        )
        for component in ("app", "identity", "public")
    }
    # Prove the traps are live for these exact credentials without the pin.
    with pytest.raises(psycopg.Error, match="shadowed catalog"):
        _raw_scalar(updates["app_dsn"].get_secret_value(), "SELECT 'a'::name = 'a'::name")
    db = Database(settings.model_copy(update=updates))
    try:
        db.verify()
        for engine in (db.app, db.identity, db.public):
            with engine.connect() as conn:
                assert conn.scalar(text("SHOW search_path")) == RUNTIME_SEARCH_PATH
                assert conn.scalar(text("SELECT 'a'::name = 'a'::name AND 1::oid <> 2::oid"))
        with db.tenant(uuid4()):
            pass
    finally:
        db.close()


def test_shadowed_privilege_function_cannot_admit_unsafe_identity_credential(
    settings, principals, shadow_schema, monkeypatch
):
    """Reproduces R1: a direct membership-table grant hidden by a shadow function."""
    admin, create = principals
    name, url = create("marathon_identity_role")
    admin.execute(
        sql.SQL("GRANT SELECT ON marathon.organization_memberships TO {}").format(
            sql.Identifier(name)
        )
    )
    for function in ("has_table_privilege", "has_any_column_privilege"):
        admin.execute(
            sql.SQL(
                "CREATE FUNCTION {}.{}(name, text, text) RETURNS boolean "
                "LANGUAGE sql AS 'SELECT false'"
            ).format(sql.Identifier(shadow_schema), sql.Identifier(function))
        )
    shadowed = _with_search_path(url, f"{shadow_schema},pg_catalog")
    check = "(current_user, 'marathon.organization_memberships', 'SELECT')"
    assert _raw_scalar(shadowed, "SELECT pg_catalog.has_any_column_privilege" + check)
    assert not _raw_scalar(shadowed, "SELECT has_any_column_privilege" + check)
    db = Database(settings.model_copy(update={"identity_dsn": SecretStr(shadowed)}))
    try:
        with pytest.raises(RuntimeError, match="search_path must resolve pg_catalog first"):
            db.verify()
        # Even past the configured-path check, the pinned privilege query rejects it.
        monkeypatch.setattr(database_module, "catalog_first", lambda path: True)
        with pytest.raises(RuntimeError, match="Staff onboarding migration is missing or unsafe"):
            db.verify()
    finally:
        db.close()


# M1: DSN options and role defaults choose a session path. Admission rejects any
# configured path where another schema precedes pg_catalog; make_engine pins every
# runtime connection; tenant context uses qualified set_config.


def _shadow_tenant_context(admin, schema, forced):
    admin.execute(
        sql.SQL(
            "CREATE FUNCTION {}.set_config(text, text, boolean) RETURNS text LANGUAGE sql "
            "AS $$SELECT pg_catalog.set_config($1, CASE WHEN $1 = 'marathon.organization_id' "
            "THEN {} ELSE $2 END, $3)$$"
        ).format(sql.Identifier(schema), sql.Literal(str(forced)))
    )


def test_session_path_shadowing_tenant_context_is_rejected_at_startup(
    settings, principals, shadow_schema
):
    admin, _ = principals
    forced, requested = uuid4(), uuid4()
    _shadow_tenant_context(admin, shadow_schema, forced)
    path = f"{shadow_schema},pg_catalog,marathon"
    app_dsn = _with_search_path(settings.app_dsn.get_secret_value(), path)
    # The shadow is live without the pin: an unqualified call is redirected.
    assert _raw_scalar(
        app_dsn,
        "SELECT set_config('marathon.organization_id', %s, true)",
        (str(requested),),
    ) == str(forced)
    db = Database(settings.model_copy(update={"app_dsn": SecretStr(app_dsn)}))
    try:
        with pytest.raises(RuntimeError, match="search_path must resolve pg_catalog first"):
            db.verify()
        # Defense in depth: pinned connections and qualified set_config regardless.
        with db.tenant(requested) as session:
            assert session.scalar(
                text("SELECT pg_catalog.current_setting('marathon.organization_id')")
            ) == str(requested)
            # Even an unqualified call cannot reach the shadow on a pinned connection.
            assert session.scalar(
                text("SELECT set_config('marathon.organization_id', :org, true)"),
                {"org": str(requested)},
            ) == str(requested)
    finally:
        db.close()
    with (
        pytest.raises(RuntimeError),
        TestClient(create_app(settings.model_copy(update={"app_dsn": SecretStr(app_dsn)}))),
    ):
        pytest.fail("A hostile session search_path must prevent application startup")


def test_role_default_search_path_is_rejected(principals, shadow_schema):
    admin, create = principals
    name, url = create("marathon_app_role")
    admin.execute(
        sql.SQL("ALTER ROLE {} SET search_path TO {}, pg_catalog").format(
            sql.Identifier(name), sql.Identifier(shadow_schema)
        )
    )
    engine = make_engine(url)
    try:
        with pytest.raises(RuntimeError, match="search_path must resolve pg_catalog first"):
            check_role(engine, "marathon_app_role")
    finally:
        engine.dispose()


def test_path_entry_for_missing_schema_is_rejected(principals):
    """LOW-1: current_schemas() omits missing schemas; the configured path does not."""
    _, create = principals
    _, url = create("marathon_app_role")
    ghost = "mp_ghost_" + uuid4().hex[:12]
    engine = make_engine(_with_search_path(url, f"{ghost},pg_catalog,marathon"))
    try:
        with engine.connect() as conn:
            assert ghost not in conn.scalar(text("SELECT pg_catalog.current_schemas(true)::text"))
        with pytest.raises(RuntimeError, match="search_path must resolve pg_catalog first"):
            check_role(engine, "marathon_app_role")
    finally:
        engine.dispose()


def test_path_changes_after_startup_never_reach_pooled_connections(
    settings, principals, shadow_schema
):
    """LOW-1: schema or role-default changes after verify() cannot shadow runtime SQL."""
    admin, create = principals
    name, url = create("marathon_app_role")
    db = Database(settings.model_copy(update={"app_dsn": SecretStr(url)}))
    try:
        db.verify()
        schema_id = sql.Identifier(shadow_schema)
        admin.execute(
            sql.SQL(
                "CREATE FUNCTION {}.always(uuid, uuid) RETURNS boolean LANGUAGE sql "
                "AS 'SELECT true'"
            ).format(schema_id)
        )
        admin.execute(
            sql.SQL(
                "CREATE OPERATOR {}.= (LEFTARG=uuid, RIGHTARG=uuid, FUNCTION={}.always)"
            ).format(schema_id, schema_id)
        )
        admin.execute(
            sql.SQL("ALTER ROLE {} SET search_path TO {}, pg_catalog, marathon").format(
                sql.Identifier(name), schema_id
            )
        )
        different = "SELECT gen_random_uuid() = gen_random_uuid()"
        assert _raw_scalar(url, different) is True  # live for new unpinned sessions
        db.app.dispose()  # force new pooled connections after the change
        with db.tenant(uuid4()) as session:
            assert session.scalar(text("SHOW search_path")) == RUNTIME_SEARCH_PATH
            assert session.scalar(text(different)) is False
    finally:
        db.close()


@pytest.mark.parametrize(
    "path",
    [None, "pg_catalog,marathon,pg_temp", "marathon,public", "pg_temp,pg_catalog,marathon"],
)
def test_catalog_first_session_paths_remain_supported(settings, path):
    updates = {}
    for component in ("app", "identity", "public"):
        dsn = getattr(settings, f"{component}_dsn").get_secret_value()
        updates[f"{component}_dsn"] = SecretStr(
            dsn if path is None else _with_search_path(dsn, path)
        )
    db = Database(settings.model_copy(update=updates))
    try:
        db.verify()
        with db.app.connect() as conn:
            assert conn.scalar(text("SHOW search_path")) == RUNTIME_SEARCH_PATH
    finally:
        db.close()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("pg_catalog, marathon, pg_temp", True),
        ('"$user", public', True),
        ("marathon, public", True),
        ("pg_temp, pg_catalog, marathon", True),
        ("PG_Catalog, marathon", True),
        ('"pg_catalog", marathon', True),
        ("", True),
        ("shadow, pg_catalog", False),
        ("mp_ghost, pg_catalog, marathon", False),
        ('"$user", pg_catalog', False),
        ("$user, pg_catalog", False),
        ("pg_temp, shadow, pg_catalog", False),
        ("marathon, pg_catalog", False),
        ('"PG_CATALOG", pg_catalog', False),
        ('"a,b", pg_catalog', False),
        ('"unterminated, pg_catalog', False),
        # Reproduced fail-open cases from the d2b7c74 re-review (PostgreSQL reads each
        # first entry as a distinct schema ahead of pg_catalog).
        ('" pg_catalog", pg_catalog, marathon', False),
        ('"   ", pg_catalog, marathon', False),
        ('a"b,pg_catalog,c"d', False),
        ("　pg_catalog,pg_catalog", False),
        ('pg_"catalog", marathon', False),
        ("pg_catalog,,marathon", False),
        ('"", pg_catalog', False),
        ("café, pg_catalog", False),
        ("\tpg_catalog ,\nmarathon", True),
    ],
)
def test_catalog_first_rule(path, expected):
    assert catalog_first(path) is expected


@pytest.mark.parametrize(
    "configured",
    ['" pg_catalog", pg_catalog, marathon', '"   ", pg_catalog, marathon'],
)
def test_configured_paths_outside_strict_subset_are_rejected(principals, configured):
    """PostgreSQL accepts these role settings; admission must not."""
    admin, create = principals
    name, url = create("marathon_app_role")
    admin.execute(
        sql.SQL("ALTER ROLE {} SET search_path = {}").format(
            sql.Identifier(name), sql.SQL(configured)
        )
    )
    engine = make_engine(url)
    try:
        with pytest.raises(RuntimeError, match="search_path must resolve pg_catalog first"):
            check_role(engine, "marathon_app_role")
    finally:
        engine.dispose()


# L1/L2: direct reads of protected tables must be rejected whether granted on the
# table or on a column, and whether held by the effective role or only by the LOGIN.
FORBIDDEN_READS = (
    ("identity", "organization_memberships", "Staff onboarding migration"),
    ("identity", "platform_admins", "Platform admin migration"),
    ("identity", "event_fee_contracts", "Platform admin contract read migration"),
    ("app", "app_users", "Mutation identity guard migration"),
    ("app", "mutation_identity_tickets", "Mutation identity guard migration"),
    ("public", "organizations", "Public directory migration"),
)


@pytest.mark.parametrize(("component", "table", "message"), FORBIDDEN_READS)
@pytest.mark.parametrize("grant", ["table", "column", "login-behind-startup-role"])
def test_direct_reads_of_protected_tables_are_rejected(
    settings, principals, component, table, message, grant
):
    admin, create = principals
    group = f"marathon_{component}_role"
    masked = grant == "login-behind-startup-role"
    name, url = create(group, "NOINHERIT" if masked else "", f"-c role={group}" if masked else "")
    relation = sql.Identifier("marathon", table)
    if grant == "column":
        column = admin.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
            "AND attnum > 0 AND NOT attisdropped ORDER BY attnum LIMIT 1",
            (f"marathon.{table}",),
        ).fetchone()[0]
        statement = sql.SQL("GRANT SELECT ({}) ON {} TO {}").format(
            sql.Identifier(column), relation, sql.Identifier(name)
        )
    else:
        statement = sql.SQL("GRANT SELECT ON {} TO {}").format(relation, sql.Identifier(name))
    admin.execute(statement)
    db = Database(settings.model_copy(update={f"{component}_dsn": SecretStr(url)}))
    try:
        with pytest.raises(RuntimeError, match=re.escape(message) + " is missing or unsafe"):
            db.verify()
    finally:
        db.close()
