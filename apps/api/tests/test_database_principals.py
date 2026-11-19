"""Authenticated LOGIN admission, through real PostgreSQL startup options (F1)."""

import os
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
from marathon_api.database import Database, catalog_first, check_role, make_engine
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
    # Bypass the session-path admission check to prove catalog reads stay qualified.
    monkeypatch.setattr(database_module, "catalog_first", lambda schemas: True)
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
# A schema listed before pg_catalog wins exact-signature lookups, so every verifier
# statement must run with a catalog-first path pinned inside its own transaction.
SHADOWED_FUNCTIONS = (
    ("has_function_privilege", "name, text, text", "boolean"),
    ("has_table_privilege", "name, text, text", "boolean"),
    ("has_schema_privilege", "name, text, text", "boolean"),
    ("to_regprocedure", "text", "regprocedure"),
    ("current_database", "", "name"),
)
SHADOWED_OPERATORS = (("=", "name"), ("<>", "name"), ("=", "oid"))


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
    for index, (operator, operand) in enumerate(SHADOWED_OPERATORS):
        function = sql.Identifier(f"trap_operator_{index}")
        admin.execute(
            sql.SQL(trap).format(
                schema=schema_id,
                name=function,
                args=sql.SQL(f"{operand}, {operand}"),
                returns=sql.SQL("boolean"),
            )
        )
        admin.execute(
            sql.SQL("CREATE OPERATOR {}.{} (LEFTARG={}, RIGHTARG={}, FUNCTION={}.{})").format(
                schema_id,
                sql.SQL(operator),
                sql.SQL(operand),
                sql.SQL(operand),
                schema_id,
                function,
            )
        )


def test_verifier_never_resolves_functions_or_operators_through_search_path(
    settings, principals, shadow_schema, monkeypatch
):
    """Every shadowable lookup raises if reached; safe credentials must still verify.

    The session-path admission check would reject this path first; bypass it so the
    pinned verification queries themselves are exercised (defense in depth).
    """
    monkeypatch.setattr(database_module, "catalog_first", lambda schemas: True)
    admin, _ = principals
    path = f"{shadow_schema},pg_catalog,marathon"
    updates = {
        f"{component}_dsn": SecretStr(
            _with_search_path(getattr(settings, f"{component}_dsn").get_secret_value(), path)
        )
        for component in ("app", "identity", "public")
    }
    db = Database(settings.model_copy(update=updates))
    try:
        # SQLAlchemy's one-time dialect setup introspects types through the session
        # path; complete it first so the traps exercise only the verifier's SQL.
        for engine in (db.app, db.identity, db.public):
            with engine.connect():
                pass
        _install_traps(admin, shadow_schema)
        # Prove the traps are live on these exact connections before trusting a pass.
        with db.app.connect() as conn, pytest.raises(Exception, match="shadowed catalog"):
            conn.execute(text("SELECT 'a'::name = 'a'::name"))
        db.verify()
        for engine in (db.app, db.identity, db.public):
            with engine.connect() as conn:
                # The pin is transaction-local; pooled connections keep their own path.
                assert shadow_schema in conn.scalar(text("SHOW search_path"))
    finally:
        db.close()


def test_shadowed_privilege_function_cannot_admit_unsafe_identity_credential(
    settings, principals, shadow_schema, monkeypatch
):
    """Reproduces R1: a direct membership-table grant hidden by has_table_privilege."""
    admin, create = principals
    name, url = create("marathon_identity_role")
    admin.execute(
        sql.SQL("GRANT SELECT ON marathon.organization_memberships TO {}").format(
            sql.Identifier(name)
        )
    )
    admin.execute(
        sql.SQL(
            "CREATE FUNCTION {}.has_table_privilege(name, text, text) RETURNS boolean "
            "LANGUAGE sql AS 'SELECT false'"
        ).format(sql.Identifier(shadow_schema))
    )
    shadowed = _with_search_path(url, f"{shadow_schema},pg_catalog")
    engine = make_engine(shadowed)
    try:
        with engine.connect() as conn:
            assert conn.scalar(
                text(
                    "SELECT pg_catalog.has_table_privilege(current_user, "
                    "'marathon.organization_memberships', 'SELECT')"
                )
            )
            assert not conn.scalar(
                text(
                    "SELECT has_table_privilege(current_user, "
                    "'marathon.organization_memberships', 'SELECT')"
                )
            )
    finally:
        engine.dispose()
    db = Database(settings.model_copy(update={"identity_dsn": SecretStr(shadowed)}))
    try:
        with pytest.raises(RuntimeError, match="search_path must resolve pg_catalog first"):
            db.verify()
        # Even past the session-path check, the pinned privilege query must reject it.
        monkeypatch.setattr(database_module, "catalog_first", lambda schemas: True)
        with pytest.raises(RuntimeError, match="Staff onboarding migration is missing or unsafe"):
            db.verify()
    finally:
        db.close()


# M1: pooled runtime connections keep the session path chosen by DSN options or
# role defaults, so admission must reject any path where another schema precedes
# pg_catalog, and runtime tenant context must use qualified set_config.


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
    engine = make_engine(app_dsn)
    try:
        with engine.connect() as conn:
            # The shadow is live: an unqualified call is redirected to another tenant.
            assert conn.scalar(
                text("SELECT set_config('marathon.organization_id', :org, true)"),
                {"org": str(requested)},
            ) == str(forced)
    finally:
        engine.dispose()
    db = Database(settings.model_copy(update={"app_dsn": SecretStr(app_dsn)}))
    try:
        with pytest.raises(RuntimeError, match="search_path must resolve pg_catalog first"):
            db.verify()
        # Defense in depth: tenant context uses qualified set_config regardless.
        with db.tenant(requested) as session:
            assert session.scalar(
                text("SELECT pg_catalog.current_setting('marathon.organization_id')")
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
    finally:
        db.close()


@pytest.mark.parametrize(
    ("schemas", "expected"),
    [
        (["pg_catalog", "marathon"], True),
        (["pg_temp_3", "pg_catalog", "public"], True),
        (["pg_catalog"], True),
        (["shadow", "pg_catalog"], False),
        (["pg_temp_3", "shadow", "pg_catalog"], False),
        (["marathon", "pg_catalog"], False),
        ([], False),
    ],
)
def test_catalog_first_rule(schemas, expected):
    assert catalog_first(schemas) is expected
