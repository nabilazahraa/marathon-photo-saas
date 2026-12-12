"""Local bootstrap and disposable test harness. Run with the API virtualenv Python."""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def run(*args: str, env: dict[str, str] | None = None, cwd: Path = ROOT) -> None:
    subprocess.run(args, cwd=cwd, env=env, check=True)


def provision(dsn: str, role: str, group: str, password: str) -> str:
    with psycopg.connect(dsn, autocommit=True) as conn:
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
            raise RuntimeError("Refusing to reuse a pre-existing LOGIN principal")
        conn.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                "NOCREATEROLE NOREPLICATION PASSWORD {}"
            ).format(sql.Identifier(role), sql.Literal(password))
        )
        conn.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(group), sql.Identifier(role)))
    parts = conninfo_to_dict(dsn)
    parts.update(user=role, password=password)
    # SQLAlchemy requires URL form; use its URL builder to escape credentials safely.
    from sqlalchemy import URL

    return URL.create(
        "postgresql+psycopg",
        username=role,
        password=password,
        host=parts.get("host", "localhost"),
        port=int(parts.get("port", 5432)),
        database=parts["dbname"],
    ).render_as_string(hide_password=False)


def initialize(dsn: str, *, baseline_tests: bool) -> None:
    if baseline_tests:
        run(
            sys.executable,
            "docs/database/tests/run_tests.py",
            env={**os.environ, "MARATHON_TEST_DSN": dsn},
        )
    else:
        with psycopg.connect(dsn) as conn:
            conn.execute((ROOT / "docs/database/marathon_photo_schema_v0_2.sql").read_text())
    run(
        sys.executable,
        "-m",
        "alembic",
        "-c",
        str(ROOT / "alembic.ini"),
        "upgrade",
        "head",
        env={**os.environ, "MARATHON_MIGRATION_DSN": dsn},
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["bootstrap", "test"])
    args = parser.parse_args()
    admin = os.environ.get("MARATHON_BOOTSTRAP_DSN")
    if not admin:
        parser.error(
            "Set MARATHON_BOOTSTRAP_DSN to a local development PostgreSQL admin connection"
        )
    parts = conninfo_to_dict(admin)
    if parts.get("host") not in {"localhost", "127.0.0.1", "db"}:
        parser.error("Bootstrap/test harness accepts only localhost or the Compose db host")
    parts["dbname"] = "postgres"
    admin = make_conninfo(**parts)
    testing = args.command == "test"
    suffix = uuid4().hex[:12]
    name = f"marathon_photo_test_{suffix}" if testing else "marathon_photo_dev"
    target = make_conninfo(admin, dbname=name)
    created_roles: list[str] = []
    with psycopg.connect(admin, autocommit=True) as conn:
        if conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            parser.error(
                "Database already exists; refusing to overwrite it. Use migrations for updates."
            )
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        initialize(target, baseline_tests=testing)
        urls = {}
        for component in ("app", "identity", "worker", "public"):
            role = f"mp_{suffix}_{component}" if testing else f"marathon_{component}"
            password = (
                secrets.token_urlsafe(32)
                if testing
                else os.environ[f"MARATHON_{component.upper()}_PASSWORD"]
            )
            urls[component] = provision(target, role, f"marathon_{component}_role", password)
            created_roles.append(role)
        if testing:
            for file in sorted((ROOT / "db/tests").glob("*.sql")):
                run(
                    os.environ.get("PSQL_BIN", "psql"),
                    "-X",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-d",
                    target,
                    "-f",
                    str(file),
                )
            env = {
                **os.environ,
                "MARATHON_TEST_DSN": target,
                "MARATHON_ENVIRONMENT": "test",
                "MARATHON_APP_DSN": urls["app"],
                "MARATHON_IDENTITY_DSN": urls["identity"],
                "MARATHON_PUBLIC_DSN": urls["public"],
                "MARATHON_LOCATOR_KEYS": '{"local":"' + secrets.token_urlsafe(48) + '"}',
                "MARATHON_LOCATOR_ACTIVE_KID": "local",
            }
            run(
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--durations=25",
                "tests",
                str(ROOT / "docs/api/tests"),
                env=env,
                cwd=ROOT / "apps/api",
            )
        else:
            print("Created marathon_photo_dev, baseline, migration and four scoped LOGIN roles.")
            print("Set API DSNs in .env using your chosen passwords; see .env.example.")
    finally:
        if testing:
            with psycopg.connect(admin, autocommit=True) as conn:
                conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
                for role in created_roles:
                    conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (psycopg.Error, KeyError, RuntimeError, subprocess.CalledProcessError):
        print(
            "Database setup/checks failed. Review the failing check; credentials are not printed.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
