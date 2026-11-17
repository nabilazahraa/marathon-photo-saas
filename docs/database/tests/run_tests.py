"""Run the Marathon Photo schema checks against a disposable PostgreSQL 16+ DB.

Example (PowerShell):
  $env:MARATHON_TEST_DSN = 'postgresql://postgres@localhost:5432/marathon_photo_test'
  $env:PSQL_BIN = 'E:\\PostgreSQL\\17\\bin\\psql.exe'  # only if psql is not on PATH
  python tests/run_tests.py

On a test database where this runner already created the schema:
  python tests/run_tests.py --tests-only

Requires psql and a pre-created, EMPTY database named marathon_photo_test*
using an account permitted to CREATE ROLE and CREATE SCHEMA. Does not drop DBs.
No production credentials should ever be supplied to this runner.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TESTS = Path(__file__).resolve().parent
SCHEMA = ROOT / "marathon_photo_schema_v0_2.sql"
TEST_FILES = [
    "00_schema_smoke.sql",
    "10_constraints.sql",
    "20_rls.sql",
    "30_biometrics.sql",
    "40_financial.sql",
    "50_photo_processing.sql",
]


def run_psql(psql: str, dsn: str, *args: str, capture: bool = False) -> str:
    command = [psql, "-X", "-v", "ON_ERROR_STOP=1", "-d", dsn, *args]
    completed = subprocess.run(
        command,
        check=False,
        text=True,
        capture_output=capture,
    )
    if completed.returncode:
        if capture and completed.stderr:
            print(completed.stderr, file=sys.stderr)
        raise RuntimeError(f"psql exited with status {completed.returncode}")
    return completed.stdout.strip() if capture else ""


def main() -> int:
    tests_only = sys.argv[1:] == ["--tests-only"]
    if sys.argv[1:] and not tests_only:
        print("Usage: python tests/run_tests.py [--tests-only]")
        return 2
    dsn = os.environ.get("MARATHON_TEST_DSN", "").strip()
    if not dsn:
        print("Set MARATHON_TEST_DSN to an empty disposable PostgreSQL test database.")
        return 2
    psql = os.environ.get("PSQL_BIN", "psql")
    try:
        name = run_psql(psql, dsn, "-At", "-c", "SELECT current_database()", capture=True)
        version = int(run_psql(
            psql, dsn, "-At", "-c", "SHOW server_version_num", capture=True
        ))
        existing = run_psql(
            psql,
            dsn,
            "-At",
            "-c",
            "SELECT count(*) FROM pg_namespace WHERE nspname = 'marathon'",
            capture=True,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"PostgreSQL preflight failed: {type(exc).__name__}: {exc}")
        return 2

    if not name.startswith("marathon_photo_test"):
        print("REFUSING: current database name must start with marathon_photo_test")
        return 2
    if version < 160000:
        print("REFUSING: tests require PostgreSQL 16 or newer")
        return 2
    if tests_only:
        if existing != "1":
            print("REFUSING: --tests-only requires an existing marathon test schema")
            return 2
        existing_tables = run_psql(
            psql, dsn, "-At", "-c",
            "SELECT count(*) FROM pg_tables WHERE schemaname='marathon'",
            capture=True,
        )
        if existing_tables != "38":
            print("REFUSING: test schema is incomplete (expected 38 tables)")
            return 2
    elif existing != "0":
        print("REFUSING: target test database already contains schema marathon; "
              "use --tests-only to rerun tests")
        return 2

    print(f"PostgreSQL {version} — verified disposable database {name}")
    try:
        if not tests_only:
            print("Creating v0.2 schema ...", flush=True)
            run_psql(psql, dsn, "-f", str(SCHEMA))
        else:
            print("Reusing existing v0.2 test schema ...", flush=True)
        for filename in TEST_FILES:
            print(f"Running {filename} ...", flush=True)
            run_psql(psql, dsn, "-f", str(TESTS / filename))
            print(f"PASS {filename}", flush=True)
    except (OSError, RuntimeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    print(f"PASS: all {len(TEST_FILES)} PostgreSQL test files completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
