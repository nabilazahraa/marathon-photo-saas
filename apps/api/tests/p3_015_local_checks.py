"""Run the unchanged disposable DB harness in a fresh local PostgreSQL 17 cluster.

Usage: python apps/api/tests/p3_015_local_checks.py
       [--focused | --p3-only | --worker-security | --races]
Generated clusters/evidence stay ignored under apps/api/tests/.storage/p3-015.
No AWS transport.
"""

import os
import re
import secrets
import socket
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg

ROOT = Path(__file__).resolve().parents[3]


def main() -> int:
    focused = sys.argv[1:] == ["--focused"]
    p3_only = sys.argv[1:] == ["--p3-only"]
    worker_security = sys.argv[1:] == ["--worker-security"]
    races = sys.argv[1:] == ["--races"]
    if sys.argv[1:] and not (focused or p3_only or worker_security or races):
        raise SystemExit("Only --focused, --p3-only, --worker-security or --races is supported")
    target = ROOT / "apps/api/tests/.storage" / "p3-015" / uuid4().hex
    target.mkdir(parents=True)
    binary = Path(os.environ.get("P3_015_PG_BIN", r"E:\PostgreSQL\17\bin"))
    version = subprocess.check_output([str(binary / "postgres.exe"), "--version"], text=True)
    if " 17." not in version:
        raise SystemExit("PostgreSQL 17 is required")
    password = secrets.token_urlsafe(40)
    password_file = target / "cluster-password"
    password_file.write_text(password, encoding="utf-8")
    guard = target / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_text(
        "import botocore.httpsession\n"
        "def deny(*args, **kwargs):\n"
        "    raise RuntimeError('Live AWS HTTP is forbidden for local verification')\n"
        "botocore.httpsession.URLLib3Session.send = deny\n",
        encoding="utf-8",
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    data = target / "cluster"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MARATHON_", "AWS_"))}
    env.update(
        MARATHON_BOOTSTRAP_DSN=(
            f"host=127.0.0.1 port={port} dbname=postgres user=postgres password={password}"
        ),
        PSQL_BIN=str(binary / "psql.exe"),
        PYTHONPATH=str(guard) + os.pathsep + str(ROOT / "apps/api/src"),
        AWS_EC2_METADATA_DISABLED="true",
        AWS_CONFIG_FILE=str(target / "no-aws-config"),
        AWS_SHARED_CREDENTIALS_FILE=str(target / "no-aws-credentials"),
        PYTHONIOENCODING="utf-8",
    )
    if focused:
        selection = (
            "synthetic_face_indexing or worker_runtime or validation or original_acceptance "
            "or bib_ocr or bib_rematching or match_review or photo_publication "
            "or pipeline_progress or admin_failed_jobs"
        )
        env["PYTEST_ADDOPTS"] = f'-k "{selection}"'
    if p3_only:
        env["PYTEST_ADDOPTS"] = '-k "synthetic_face_indexing"'
    if races:
        env["PYTEST_ADDOPTS"] = (
            '-k "failed_jobs_locked_transition_concurrency or '
            "failed_jobs_revocation_wins_waiting_retry or "
            'failed_jobs_retry_preserves_original_reference_protection"'
        )
    env["UV_PROJECT_ENVIRONMENT"] = str(ROOT / "apps/api/tests/.storage/p3_015_venv")
    env["UV_CACHE_DIR"] = str(ROOT / "apps/api/tests/.storage/p3_015_uv_cache")
    env["UV_NO_SYNC"] = "true"
    uv = Path(sys.base_prefix) / "Scripts/uv.exe"
    started = False
    with (target / "cluster-setup.log").open("w", encoding="utf-8") as setup:
        try:
            subprocess.run(
                [
                    str(binary / "initdb.exe"),
                    "-D",
                    str(data),
                    "-U",
                    "postgres",
                    "--encoding=UTF8",
                    "--locale=C",
                    "--auth=scram-sha-256",
                    "--pwfile",
                    str(password_file),
                ],
                check=True,
                stdout=setup,
                stderr=subprocess.STDOUT,
            )
            subprocess.run(
                [
                    str(binary / "pg_ctl.exe"),
                    "-D",
                    str(data),
                    "-l",
                    str(target / "server.log"),
                    "-o",
                    f"-h 127.0.0.1 -p {port} -F -c synchronous_commit=off -c full_page_writes=off "
                    "-c log_statement=none -c log_min_error_statement=panic "
                    "-c log_min_messages=panic",
                    "-w",
                    "start",
                ],
                check=True,
                stdout=setup,
                stderr=subprocess.STDOUT,
            )
            started = True
            print(
                f"Isolated PostgreSQL 17 verification; evidence: {target.relative_to(ROOT)}",
                flush=True,
            )
            with (target / "verification.log").open("w", encoding="utf-8") as output:
                result = subprocess.run(
                    [str(uv), "run", "--project", "apps/api", "python"]
                    + (
                        ["-m", "pytest", "-q", "db/tests/test_worker_event_controls.py"]
                        if worker_security
                        else ["scripts/db.py", "test"]
                    ),
                    cwd=ROOT,
                    env=env,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                )
            # Report only test summaries; SQL/server output and random secrets stay private.
            lines = (
                (target / "verification.log")
                .read_text(encoding="utf-8", errors="replace")
                .splitlines()
            )
            for line in lines:
                if re.search(
                    r"\b\d+ (?:passed|failed|skipped|deselected|warnings?)\b", line
                ) or line.startswith(("FAILED ", "ERROR ", "SKIPPED ")):
                    print(line, flush=True)
            print(f"Harness exit: {result.returncode}", flush=True)
            with psycopg.connect(env["MARATHON_BOOTSTRAP_DSN"]) as connection:
                assert not connection.execute(
                    "SELECT FROM pg_database WHERE datname LIKE 'marathon_photo_test_%'"
                ).fetchall(), "Disposable database cleanup incomplete"
                assert not connection.execute(
                    "SELECT FROM pg_roles WHERE rolname LIKE 'mp_%'"
                ).fetchall(), "Disposable LOGIN cleanup incomplete"
            print("Verified disposable database and LOGIN cleanup", flush=True)
            return result.returncode
        finally:
            password_file.unlink(missing_ok=True)
            if started:
                subprocess.run(
                    [str(binary / "pg_ctl.exe"), "-D", str(data), "-m", "fast", "-w", "stop"],
                    check=True,
                    stdout=setup,
                    stderr=subprocess.STDOUT,
                )
                print("Stopped isolated PostgreSQL cluster", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
