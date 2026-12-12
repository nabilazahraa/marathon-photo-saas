"""One-off private ECS database initialization; never a runtime startup migration.

Default mode is verify. Initialize refuses any existing schema or service/definer
role; a partial attempt requires operator recovery, never automatic reset.
"""

import argparse
import hashlib
import io
import json
import os
import re
import secrets
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from marathon_api.hosted_runtime import aws_client, bootstrap_secret, database_url, login_secret

COMPONENTS = ("app", "identity", "worker", "public")
EXPECTED_HEAD = "0031"
INITIALIZER = "marathon_initializer"
SCHEMA_OWNER = "marathon_schema_owner"
BASE_GROUPS = tuple(f"marathon_{name}_role" for name in COMPONENTS) + ("marathon_platform_auditor",)


def verify_bootstrap_sources(root: Path) -> None:
    """Unapproved historical sources cannot enter the new bootstrap protocol.

    Six source changes are supplied as an explicit review patch. The real release
    stays blocked until those exact changes are approved and applied. Disposable
    tests replay an explicitly labelled candidate copy, never mutate this tree.
    """
    manifest = json.loads(
        (root / "docs/exec-plans/p3-rds-bootstrap-guard-hashes.json").read_text("utf-8")
    )
    if len(manifest) != 6 or any(
        not name.startswith("db/migrations/")
        or not (root / name).resolve().is_relative_to((root / "db/migrations").resolve())
        or hashlib.sha256((root / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        != entry["candidate_lf_sha256"]
        for name, entry in manifest.items()
    ):
        raise ValueError("hosted_bootstrap_role_guards_require_review")


def release_roles(root: Path) -> tuple[str, ...]:
    files = [root / "docs/database/marathon_photo_schema_v0_2.sql"]
    files.extend(sorted((root / "db/migrations").glob("*.sql")))
    return tuple(
        sorted(
            {
                role
                for path in files
                for role in re.findall(r"CREATE ROLE (marathon_[a-z_]+)\b", path.read_text("utf-8"))
            }
        )
    )


def verify_release(root: Path) -> None:
    manifest = json.loads((root / "docs/database/baseline-sha256.json").read_text("utf-8"))
    for name, digest in manifest.items():
        path = (root / name).resolve()
        if (
            not path.is_relative_to(root.resolve())
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest
        ):
            raise ValueError("release_baseline_mismatch")
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "db/migrations"))
    from alembic.script import ScriptDirectory

    if ScriptDirectory.from_config(config).get_heads() != [EXPECTED_HEAD]:
        raise ValueError("release_migration_head_mismatch")


def initialize_empty(
    connection: Any, root: Path, credentials: dict[str, dict[str, str]], migration_dsn: str
) -> None:
    """Real PostgreSQL operation; network/account preflight is owned by main()."""
    verify_release(root)
    helpers = release_roles(root)
    names = list(helpers) + [f"marathon_{component}" for component in COMPONENTS]
    if connection.execute("SELECT to_regnamespace('marathon')").fetchone()[0] is not None:
        raise ValueError("database_not_empty")
    if connection.execute("SELECT 1 FROM pg_roles WHERE rolname=ANY(%s)", (names,)).fetchone():
        raise ValueError("existing_service_roles")
    if connection.execute(
        "SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
        "AND n.nspname NOT LIKE 'pg_toast%' AND c.relkind IN ('r','p','v','m','S') LIMIT 1"
    ).fetchone():
        raise ValueError("database_not_empty")
    verify_bootstrap_sources(root)
    principal = connection.execute(
        "SELECT rolname,rolsuper,rolbypassrls,rolcreaterole,rolcanlogin,rolreplication "
        "FROM pg_roles WHERE rolname=current_user AND current_user=session_user"
    ).fetchone()
    if principal != ("marathon_bootstrap", False, False, True, True, False):
        raise ValueError("unsafe_bootstrap_principal")
    if connection.execute(
        "SELECT 1 FROM pg_roles WHERE rolname=ANY(%s)", ([INITIALIZER, SCHEMA_OWNER],)
    ).fetchone():
        raise ValueError("existing_service_roles")
    password = secrets.token_urlsafe(48)
    # Stable groups are created by the operator, never by the disposable role.
    # Thus their ADMIN grantor survives cleanup; runtime membership grants are
    # made only by the operator after replay, never by the disposable initializer.
    with connection.transaction():
        connection.execute("SET LOCAL createrole_self_grant = ''")
        for role in (*BASE_GROUPS, SCHEMA_OWNER):
            connection.execute(
                sql.SQL(
                    "CREATE ROLE {} NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOINHERIT"
                ).format(sql.Identifier(role))
            )
        connection.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                "CREATEROLE NOREPLICATION NOINHERIT PASSWORD {}"
            ).format(sql.Identifier(INITIALIZER), sql.Literal(password))
        )
        connection.execute(
            sql.SQL("GRANT CONNECT,CREATE ON DATABASE {} TO {}").format(
                sql.Identifier(connection.info.dbname), sql.Identifier(INITIALIZER)
            )
        )
        # PostgreSQL 15+ public schema belongs to pg_database_owner. Alembic's
        # version table needs this temporary grant, removed by DROP OWNED below.
        connection.execute(
            sql.SQL("GRANT USAGE,CREATE ON SCHEMA public TO {}").format(sql.Identifier(INITIALIZER))
        )
    parameters = conninfo_to_dict(
        migration_dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    )
    parameters.update(user=INITIALIZER, password=password)
    replay_dsn = make_conninfo(
        **{key: str(value) for key, value in parameters.items() if value is not None}
    )
    succeeded = False
    try:
        with psycopg.connect(replay_dsn, autocommit=True) as replay:
            replay.execute("SET createrole_self_grant = 'set, inherit'")
            replay.execute(
                (root / "docs/database/marathon_photo_schema_v0_2.sql").read_text("utf-8")
            )
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "db/migrations"))
        config.attributes.update(migration_dsn=replay_dsn, temporary_initializer=True)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            command.upgrade(config, EXPECTED_HEAD)
        with connection.transaction():
            for role in (INITIALIZER, SCHEMA_OWNER):
                connection.execute(
                    sql.SQL("GRANT {} TO marathon_bootstrap WITH INHERIT TRUE, SET TRUE").format(
                        sql.Identifier(role)
                    )
                )
            connection.execute(
                sql.SQL("REASSIGN OWNED BY {} TO {}").format(
                    sql.Identifier(INITIALIZER), sql.Identifier(SCHEMA_OWNER)
                )
            )
            connection.execute("GRANT SELECT ON public.alembic_version TO marathon_bootstrap")
            connection.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(INITIALIZER)))
            connection.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(INITIALIZER)))
            connection.execute(
                sql.SQL("REVOKE {} FROM marathon_bootstrap GRANTED BY marathon_bootstrap").format(
                    sql.Identifier(SCHEMA_OWNER)
                )
            )
        # All definer roles must return to the original zero-membership contract.
        authorities = sorted(set(helpers) - set(BASE_GROUPS))
        if connection.execute(
            "SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid IN (m.member,m.roleid) "
            "WHERE r.rolname=ANY(%s)",
            (authorities,),
        ).fetchone():
            raise ValueError("unsafe_authority_relationships")
        with connection.transaction():
            for component in COMPONENTS:
                credential = credentials[component]
                connection.execute(
                    sql.SQL(
                        "CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                        "NOCREATEROLE NOREPLICATION PASSWORD {}"
                    ).format(
                        sql.Identifier(credential["username"]), sql.Literal(credential["password"])
                    )
                )
                connection.execute(
                    sql.SQL("GRANT {} TO {} WITH ADMIN FALSE").format(
                        sql.Identifier(f"marathon_{component}_role"),
                        sql.Identifier(credential["username"]),
                    )
                )
        succeeded = True
    finally:
        if (
            not succeeded
            and connection.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (INITIALIZER,)
            ).fetchone()
        ):
            # Preserve partial state for explicit recovery; never reset/replay it.
            # An interrupted candidate must not leave a usable privileged LOGIN.
            connection.execute(
                sql.SQL("ALTER ROLE {} NOLOGIN PASSWORD NULL").format(sql.Identifier(INITIALIZER))
            )


def verify_initialized(connection: Any) -> None:
    if connection.execute("SELECT version_num FROM public.alembic_version").fetchall() != [
        (EXPECTED_HEAD,)
    ]:
        raise ValueError("database_migration_mismatch")


def run(mode: str, root: Path) -> None:
    expected = os.environ["MARATHON_EXPECTED_ACCOUNT"]
    if not re.fullmatch(r"[0-9]{12}", expected):
        raise ValueError("account_unavailable")
    if aws_client("sts").get_caller_identity()["Account"] != expected:
        raise ValueError("account_mismatch")
    instance = aws_client("rds").describe_db_instances(
        DBInstanceIdentifier="marathonphotodev-database-v1"
    )["DBInstances"][0]
    host = os.environ["MARATHON_DB_HOST"]
    if (
        instance["PubliclyAccessible"]
        or instance["Engine"] != "postgres"
        or not instance["EngineVersion"].startswith("17.")
        or instance["DBInstanceArn"].split(":")[4] != expected
        or instance["Endpoint"]["Address"] != host
        or instance["Endpoint"]["Port"] != 5432
        or instance["DBName"] != "marathon_photo_dev"
    ):
        raise ValueError("database_target_mismatch")
    secrets = aws_client("secretsmanager")
    credentials = {
        component: login_secret(
            secrets, os.environ[f"MARATHON_{component.upper()}_SECRET_ARN"], component
        )
        for component in COMPONENTS
    }
    bootstrap = bootstrap_secret(secrets, os.environ["MARATHON_BOOTSTRAP_SECRET_ARN"])
    dsn = database_url(bootstrap, host, os.environ["MARATHON_DB_SSLROOTCERT"])
    with psycopg.connect(
        dsn.replace("postgresql+psycopg://", "postgresql://", 1), autocommit=True
    ) as connection:
        if connection.info.server_version // 10000 != 17:
            raise ValueError("database_version_mismatch")
        tls = connection.execute(
            "SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()"
        ).fetchone()
        if tls is None or not tls[0]:
            raise ValueError("database_tls_required")
        lock = connection.execute("SELECT pg_try_advisory_lock(731961,16)").fetchone()
        if lock is None or not lock[0]:
            raise ValueError("initialization_busy")
        try:
            verify_release(root)
            if mode == "initialize":
                initialize_empty(connection, root, credentials, dsn)
            verify_initialized(connection)
        finally:
            connection.execute("SELECT pg_advisory_unlock(731961,16)")
    # Verify using actual LOGINs, including ownership, inherited roles and scoped grants.
    from pydantic import SecretStr

    from marathon_api.database import Database, WorkerDatabase
    from marathon_api.settings import Settings, WorkerSettings
    from marathon_api.worker.bib_rematch import verify_matching

    dsns = {
        component + "_dsn": database_url(
            credentials[component], host, os.environ["MARATHON_DB_SSLROOTCERT"]
        )
        for component in ("app", "identity", "public")
    }
    api_parameters: dict[str, Any] = {
        "_env_file": None,
        **dsns,
        "locator_keys": {"verification": "x" * 32},
        "locator_active_kid": "verification",
    }
    worker_parameters: dict[str, Any] = {
        "_env_file": None,
        "worker_dsn": SecretStr(
            database_url(credentials["worker"], host, os.environ["MARATHON_DB_SSLROOTCERT"])
        ),
    }
    database = Database(Settings(**api_parameters))
    worker = WorkerDatabase(WorkerSettings(**worker_parameters))
    try:
        database.verify()
        worker.verify()
        worker.verify_validation()
        worker.verify_cleanup()
        verify_matching(worker)
    finally:
        database.close()
        worker.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["verify", "initialize"], default="verify")
    parser.add_argument("--approval-reference", required=True)
    args = parser.parse_args()
    if not args.approval_reference.strip():
        return 1
    try:
        run(args.mode, Path(os.environ.get("MARATHON_RELEASE_ROOT", "/app/release")))
    except ValueError as error:
        if str(error) == "hosted_bootstrap_role_guards_require_review":
            print("hosted_bootstrap_role_guards_require_review")
        else:
            print("hosted_database_initialization_failed")
        return 1
    except Exception:
        print("hosted_database_initialization_failed")
        return 1
    print("hosted_database_verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
