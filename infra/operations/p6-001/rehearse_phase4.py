"""Rehearse the pinned Phase 4 SQL upgrade in a fresh loopback-only PG17 cluster.

This is QA, not a live migration operator. RDS master's ADMIN capability is
emulated by the disposable cluster supervisor. No AWS or development DSN input.
"""

from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import event
from sqlalchemy.engine import Engine

ROOT = Path(__file__).resolve().parents[3]
SOURCE = "ba196f696d20f092024ed5a1fff34964c851cf1c"
BASELINE = "30c2888698ddef71039ecccc3bebddcc6cfdd44e"
FUNCTION = "marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric)"


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def extract_source(revision: str, destination: Path) -> None:
    archive = subprocess.run(
        [
            "git",
            "-c",
            "core.autocrlf=false",
            "archive",
            "--format=zip",
            revision,
            "db/migrations",
            "docs/database",
            "docs/exec-plans/p3-rds-bootstrap-guard-hashes.json",
            "alembic.ini",
            "apps/api/src",
        ],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout
    with zipfile.ZipFile(io.BytesIO(archive)) as handle:
        for name in handle.namelist():
            require(
                (destination / name).resolve().is_relative_to(destination.resolve()),
                "unsafe_source_archive",
            )
        handle.extractall(destination)


def upgrade(source: Path, dsn: str) -> None:
    config = Config(str(source / "alembic.ini"))
    config.set_main_option("script_location", str(source / "db/migrations"))
    config.attributes.update(migration_dsn=dsn, temporary_initializer=True)
    engines = set()

    def remember(connection):
        engines.add(connection.engine)

    event.listen(Engine, "engine_connect", remember)
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            command.upgrade(config, "0026")
    finally:
        event.remove(Engine, "engine_connect", remember)
        for engine in engines:
            engine.dispose()


def rehearse(pg_bin: Path, operator_qa=None) -> dict[str, object]:
    run = ROOT / "infra/.tools" / ("phase4-rehearsal-" + secrets.token_hex(6))
    run.mkdir(parents=True)
    data = run / "cluster"
    require(
        data.resolve().is_relative_to((ROOT / "infra/.tools").resolve()), "disposable_path_required"
    )
    source = run / "source"
    baseline = run / "baseline17"
    extract_source(SOURCE, source)
    extract_source(BASELINE, baseline)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    def pg(name, *args):
        executable = name + (".exe" if os.name == "nt" else "")
        result = subprocess.run(
            [str(pg_bin / executable), *map(str, args)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=90,
        )
        require(result.returncode == 0, "disposable_pg_command_failed")

    pg(
        "initdb",
        "-D",
        data,
        "-U",
        "phase4_qa_supervisor",
        "--auth=trust",
        "--encoding=UTF8",
        "--no-locale",
    )
    with (data / "postgresql.conf").open("a") as handle:
        handle.write(
            f"\nlisten_addresses='127.0.0.1'\nport={port}\nlog_statement='none'\n"
            "log_min_error_statement='panic'\nlog_parameter_max_length_on_error=0\n"
            "log_min_messages='panic'\nclient_min_messages='error'\n"
            "logging_collector=off\nlog_destination='stderr'\n"
            "unix_socket_directories=''\n"
        )
    pg("pg_ctl", "-D", data, "-l", os.devnull, "-w", "start")
    phase = "baseline17"
    db = "marathon_photo_test_phase4_" + secrets.token_hex(6)
    try:
        with psycopg.connect(
            host="127.0.0.1",
            port=port,
            dbname="postgres",
            user="phase4_qa_supervisor",
            autocommit=True,
        ) as supervisor:
            require(
                supervisor.info.host == "127.0.0.1"
                and supervisor.info.server_version // 10000 == 17,
                "local_pg17_required",
            )
            supervisor.execute(
                "CREATE ROLE marathon_bootstrap LOGIN CREATEROLE NOSUPERUSER "
                "NOBYPASSRLS NOCREATEDB NOREPLICATION"
            )
            supervisor.execute(
                sql.SQL("CREATE DATABASE {} OWNER marathon_bootstrap").format(sql.Identifier(db))
            )
            sys.path.insert(0, str(source / "apps/api/src"))
            spec = importlib.util.spec_from_file_location(
                "baseline17_initializer",
                baseline / "apps/api/src/marathon_api/initialize_hosted.py",
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            credentials = {
                name: {"username": "marathon_" + name, "password": secrets.token_urlsafe(48)}
                for name in ("app", "identity", "public", "worker")
            }
            dsn = f"host=127.0.0.1 port={port} user=marathon_bootstrap dbname={db}"
            with psycopg.connect(dsn, autocommit=True) as bootstrap:
                require(
                    bootstrap.info.dbname.startswith("marathon_photo_test_"),
                    "disposable_database_required",
                )
                module.initialize_empty(bootstrap, baseline, credentials, dsn)
                require(
                    bootstrap.execute("SELECT version_num FROM public.alembic_version").fetchall()
                    == [("0017",)],
                    "baseline_head",
                )
                if operator_qa is not None:
                    # Focused tests of the new attended operator reuse only the
                    # disposable baseline fixture, not the completed rehearsal.
                    return operator_qa(bootstrap, supervisor, source, dsn, db)
                phase = "temporary_authority_setup"
                password = secrets.token_urlsafe(48)
                bootstrap.execute(
                    sql.SQL(
                        "CREATE ROLE marathon_initializer LOGIN CREATEROLE "
                        "NOSUPERUSER NOBYPASSRLS NOCREATEDB NOREPLICATION NOINHERIT "
                        "PASSWORD {}"
                    ).format(sql.Literal(password))
                )
                bootstrap.execute(
                    "GRANT marathon_schema_owner TO marathon_initializer WITH "
                    "ADMIN FALSE, INHERIT TRUE, SET TRUE"
                )
                # Local supervisor emulates the RDS master's ADMIN-without-membership
                # capability. This is not authority granted to a runtime principal.
                supervisor.execute(
                    "GRANT marathon_public_directory_resolver TO "
                    "marathon_initializer WITH ADMIN TRUE, INHERIT FALSE, SET "
                    "FALSE"
                )
                bootstrap.execute(
                    sql.SQL("GRANT CONNECT ON DATABASE {} TO marathon_initializer").format(
                        sql.Identifier(db)
                    )
                )
                init_dsn = (
                    f"host=127.0.0.1 port={port} dbname={db} "
                    f"user=marathon_initializer password={password}"
                )
                with psycopg.connect(init_dsn, autocommit=True) as temporary:
                    temporary.execute(
                        "GRANT marathon_public_directory_resolver TO "
                        "marathon_initializer WITH ADMIN FALSE, INHERIT TRUE, SET "
                        "TRUE"
                    )
                phase = "rollback_without_required_grant"
                failed_as_expected = False
                try:
                    upgrade(source, init_dsn)
                except Exception as error:
                    failed_as_expected = (
                        getattr(getattr(error, "orig", error), "sqlstate", None) == "42501"
                    )
                require(failed_as_expected, "missing_grant_should_stop")
                require(
                    bootstrap.execute("SELECT version_num FROM public.alembic_version").fetchall()
                    == [("0017",)],
                    "atomic_head_rollback",
                )
                with psycopg.connect(
                    host="127.0.0.1",
                    port=port,
                    dbname=db,
                    user="phase4_qa_supervisor",
                    autocommit=True,
                ) as owner:
                    require(
                        owner.execute(
                            "SELECT to_regclass('marathon.participant_auth_rate_limits')"
                        ).fetchone()
                        == (None,),
                        "atomic_ddl_rollback",
                    )
                    function_before = owner.execute(
                        (
                            "SELECT p.oid,p.proowner,pg_get_functiondef(p.oid) FROM "
                            "pg_proc p WHERE p.oid=%s::regprocedure"
                        ),
                        (FUNCTION,),
                    ).fetchone()
                    owner.execute(
                        sql.SQL(
                            "GRANT EXECUTE ON FUNCTION {} TO marathon_schema_owner WITH "
                            "GRANT OPTION"
                        ).format(sql.SQL(FUNCTION))
                    )
                    phase = "in_place_upgrade"
                    upgrade(source, init_dsn)
                    phase = "authority_cleanup"
                    # Transfer only the intended new definer's grant before removing
                    # the temporary bridge and its dependent duplicate via CASCADE.
                    with owner.transaction():
                        owner.execute(
                            sql.SQL("GRANT EXECUTE ON FUNCTION {} TO marathon_face_search").format(
                                sql.SQL(FUNCTION)
                            )
                        )
                        owner.execute(
                            sql.SQL(
                                "REVOKE EXECUTE ON FUNCTION {} FROM marathon_schema_owner CASCADE"
                            ).format(sql.SQL(FUNCTION))
                        )
                    with psycopg.connect(init_dsn, autocommit=True) as cleanup:
                        bootstrap.execute("ALTER ROLE marathon_initializer NOLOGIN PASSWORD NULL")
                        with cleanup.transaction():
                            cleanup.execute(
                                "REASSIGN OWNED BY marathon_initializer TO marathon_schema_owner"
                            )
                            cleanup.execute("DROP OWNED BY marathon_initializer RESTRICT")
                    bootstrap.execute(
                        sql.SQL("REVOKE CONNECT ON DATABASE {} FROM marathon_initializer").format(
                            sql.Identifier(db)
                        )
                    )
                    bootstrap.execute("DROP ROLE marathon_initializer")
                    phase = "catalog_verification"
                    require(
                        bootstrap.execute(
                            "SELECT version_num FROM public.alembic_version"
                        ).fetchall()
                        == [("0026",)],
                        "target_head",
                    )
                    require(
                        owner.execute(
                            (
                                "SELECT p.oid,p.proowner,pg_get_functiondef(p.oid) FROM "
                                "pg_proc p WHERE p.oid=%s::regprocedure"
                            ),
                            (FUNCTION,),
                        ).fetchone()
                        == function_before,
                        "old_function_changed",
                    )
                    require(
                        not owner.execute(
                            "SELECT 1 FROM pg_roles WHERE rolname='marathon_initializer'"
                        ).fetchall(),
                        "temporary_role_survived",
                    )
                    require(
                        not owner.execute(
                            "SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid IN "
                            "(m.roleid,m.member) WHERE r.rolname IN "
                            "('marathon_public_directory_resolver','marathon_participant_rate_limiter','marathon_face_retention','marathon_face_search')"
                        ).fetchall(),
                        "definer_membership_survived",
                    )
                    require(
                        owner.execute(
                            (
                                "SELECT "
                                "has_function_privilege('marathon_app_role',"
                                "'marathon.participant_event_organization(uuid)','EXECUTE'),"
                                "has_function_privilege('marathon_app_role',"
                                "'marathon.participant_auth_rate_hit(bytea,integer,integer)',"
                                "'EXECUTE'),"
                                "has_function_privilege('marathon_face_search',%s,'EXECUTE'),"
                                "has_function_privilege('marathon_schema_owner',%s,"
                                "'EXECUTE WITH GRANT OPTION')"
                            ),
                            (FUNCTION, FUNCTION),
                        ).fetchone()
                        == (True, True, True, False),
                        "function_grants",
                    )
                    for name in ("app", "identity", "public", "worker"):
                        require(
                            owner.execute(
                                (
                                    "SELECT NOT (rolsuper OR rolbypassrls OR rolcreaterole OR "
                                    "rolcreatedb OR rolreplication) AND rolcanlogin FROM "
                                    "pg_roles WHERE rolname=%s"
                                ),
                                ("marathon_" + name,),
                            ).fetchone()
                            == (True,),
                            "runtime_role_attributes",
                        )
                phase = "prior_application_worker_startup"
                from sqlalchemy import URL

                from marathon_api.settings import Settings, WorkerSettings

                old_spec = importlib.util.spec_from_file_location(
                    "prior_database_guards", baseline / "apps/api/src/marathon_api/database.py"
                )
                old_module = importlib.util.module_from_spec(old_spec)
                old_spec.loader.exec_module(old_module)
                dsns = {
                    name + "_dsn": URL.create(
                        "postgresql+psycopg",
                        username=value["username"],
                        password=value["password"],
                        host="127.0.0.1",
                        port=port,
                        database=db,
                    ).render_as_string(hide_password=False)
                    for name, value in credentials.items()
                }
                database = old_module.Database(
                    Settings(
                        _env_file=None,
                        app_dsn=dsns["app_dsn"],
                        identity_dsn=dsns["identity_dsn"],
                        public_dsn=dsns["public_dsn"],
                        locator_keys={"qa": "x" * 48},
                        locator_active_kid="qa",
                    )
                )
                worker = old_module.WorkerDatabase(WorkerSettings(worker_dsn=dsns["worker_dsn"]))
                try:
                    database.verify()
                    worker.verify()
                    worker.verify_validation()
                    worker.verify_cleanup()
                finally:
                    database.close()
                    worker.close()
                result = {
                    "sourceSha": SOURCE,
                    "baselineSha": BASELINE,
                    "postgresMajor": 17,
                    "upgrade": ["0017", "0018", "0021", "0020", "0019", "0022", "0026"],
                    "negativeAuthorityCaseStopped": True,
                    "failedUpgradeRolledBackDdlAndHead": True,
                    "temporaryRoleRemoved": True,
                    "definerMembershipsZero": True,
                    "oldFunctionBodyOwnerAndOidUnchanged": True,
                    "intendedGrantsPreserved": True,
                    "runtimeLoginAttributesPreserved": True,
                    "priorApplicationAndWorkerStartupGuardsPass": True,
                    "awsCalls": 0,
                    "serverLogPersisted": False,
                    "liveMigrationOperatorValidated": False,
                    "limitation": (
                        "Local supervisor emulates RDS ADMIN; live "
                        "exact-head/authority/backup preflight and reviewed attended "
                        "launcher remain mandatory"
                    ),
                }
                (run / "result.json").write_bytes((json.dumps(result, indent=2) + "\n").encode())
                return result
    except Exception as error:
        # No raw provider/SQL message, statement, connection string or credential.
        original = getattr(error, "orig", error)
        print(
            json.dumps(
                {
                    "rehearsalFailed": True,
                    "phase": phase,
                    "sqlstate": getattr(original, "sqlstate", None),
                    "detailsOmitted": True,
                }
            )
        )
        raise SystemExit(1) from None
    finally:
        pg("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(rehearse(args.pg_bin)))
