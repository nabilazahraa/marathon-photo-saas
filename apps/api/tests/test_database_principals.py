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

from marathon_api.database import Database, check_role, make_engine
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


def test_startup_search_path_cannot_shadow_role_catalog(principals):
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
