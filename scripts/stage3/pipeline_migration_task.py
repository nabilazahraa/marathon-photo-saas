"""P6-002 part 2: private ECS entry point that migrates the development database.

Started by the MarathonPhotoDev-MigrationStarter state machine (infra
lib/deploy-pipeline-stack.ts) with a fixed command and the Initializer task role; the GitHub
deploy role can ask the state machine to run a task definition of the API family, but can
neither run tasks nor pass the Initializer role itself. The deploy job never handles the
database password: this task reads the bootstrap secret inside the private network.

Trust (owner decision, nabilazahraa, 11 Dec 2026): the image is the one the approved deploy
job built and pushed, so an approved hosted-dev deploy job is trusted at the database master
level. The required-reviewer approval in hosted-dev is the gate; nothing here can tell a
reviewed image from another one the deploy role pushed.

Everything it runs is in its own image: this file, pipeline_migration.py, the reviewed Phase 3
core (migrate_0017.py) and the migrations with their specs. It migrates from the live head to
the image head (or does nothing when they are equal) and prints one JSON line of fixed labels,
booleans and revision numbers; never SQL, endpoints, errors or secret values.
"""

from __future__ import annotations

import importlib.util
import io
import json
import logging
import os
import re
import time
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

ACCOUNT = "089296488629"
REGION = "us-east-1"
DATABASE = "marathon_photo_dev"
INSTANCE = "marathonphotodev-database-v1"
RESOURCE_ID = "db-PGGQDMOTSYEX3J4E4QDKCEC3AA"
HOST = INSTANCE + ".cuzqu6ogwmuq.us-east-1.rds.amazonaws.com"
KEY = f"arn:aws:kms:{REGION}:{ACCOUNT}:key/e133fd5b-ac79-481c-9388-fd26f31aae72"
BOOTSTRAP = f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:marathon-photo/dev/bootstrap-KmiLeD"
CLUSTER = f"arn:aws:ecs:{REGION}:{ACCOUNT}:cluster/marathon-photo-dev"
FAMILY = "marathon-photo-dev-api"
REPOSITORY = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/marathon-photo-dev-api"
ROLE = re.compile(
    rf"arn:aws:sts::{ACCOUNT}:assumed-role/MarathonPhotoDev-Initializer/[A-Za-z0-9+=,.@_-]+"
)
# A point-in-time restore must reach to within this many seconds of now before we migrate.
RESTORABLE_WITHIN = 900
EVIDENCE_KEYS = {
    "setup_committed",
    "migration_committed",
    "cleanup_completed",
    "catalog_verified",
    "temporary_login_disabled",
    "authority_restored",
}
LABELS = {
    "migration_cleanup_pending_inspect_without_retry",
    "function_authority_restore_pending_inspect_without_retry",
    "migration_stopped_inspect_without_retry",
}


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def ecs_metadata() -> dict[str, Any]:
    uri = os.environ.get("ECS_CONTAINER_METADATA_URI_V4", "")
    require(
        re.fullmatch(r"http://169\.254\.170\.2/v4/[A-Za-z0-9_-]+", uri),
        "private_ecs_metadata_required",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(uri + "/task", timeout=3) as response:
        data = response.read(65537)
    require(len(data) <= 65536, "ecs_metadata_size")
    value = json.loads(data)
    require(isinstance(value, dict), "ecs_metadata_object")
    return value


def image_digest(metadata: dict[str, Any]) -> str:
    """This task runs one API container of the API family, pinned by digest."""
    require(
        metadata.get("Cluster") == CLUSTER
        and metadata.get("Family") == FAMILY
        and isinstance(metadata.get("TaskARN"), str)
        and re.fullmatch(
            rf"arn:aws:ecs:{REGION}:{ACCOUNT}:task/marathon-photo-dev/[0-9a-f]{{32}}",
            metadata["TaskARN"],
        ),
        "private_ecs_task_binding",
    )
    containers = [
        c for c in metadata.get("Containers", []) if isinstance(c, dict) and c.get("Name") == "api"
    ]
    require(len(containers) == 1, "ecs_container_binding")
    image = str(containers[0].get("Image", ""))
    require(
        re.fullmatch(re.escape(REPOSITORY) + r"@sha256:[0-9a-f]{64}", image), "ecs_image_binding"
    )
    return image.rsplit("@", 1)[1]


def load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "operator_source_unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run() -> dict[str, Any]:
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from marathon_api.hosted_runtime import aws_client, bootstrap_secret, database_url

    require(
        not any(name.startswith("AWS_ENDPOINT_URL") for name in os.environ), "endpoint_override"
    )
    require(os.environ.get("AWS_DEFAULT_REGION", REGION) == REGION, "region_binding")
    identity = aws_client("sts").get_caller_identity()
    require(
        identity.get("Account") == ACCOUNT and ROLE.fullmatch(str(identity.get("Arn", ""))),
        "private_initializer_role",
    )
    image = image_digest(ecs_metadata())
    require(os.environ.get("MARATHON_DB_HOST") == HOST, "original_environment_binding")
    instance = aws_client("rds").describe_db_instances(DBInstanceIdentifier=INSTANCE)[
        "DBInstances"
    ][0]
    require(
        instance["DbiResourceId"] == RESOURCE_ID
        and instance["Endpoint"]["Address"] == HOST
        and instance["Endpoint"]["Port"] == 5432
        and instance["DBName"] == DATABASE
        and instance["DBInstanceStatus"] == "available"
        and instance["PubliclyAccessible"] is False
        and instance["StorageEncrypted"] is True
        and instance["KmsKeyId"] == KEY
        and instance["DeletionProtection"] is True
        and instance["BackupRetentionPeriod"] >= 1,
        "live_database_binding",
    )
    restorable = instance.get("LatestRestorableTime")
    require(
        restorable is not None and 0 <= time.time() - restorable.timestamp() < RESTORABLE_WITHIN,
        "recent_restorable_backup_required",
    )
    here = Path(__file__).resolve()
    core = load("reviewed_phase3_core", here.with_name("migrate_0017.py"))
    pipeline = load("pipeline_migration", here.with_name("pipeline_migration.py"))
    ca_path = Path(os.environ["MARATHON_DB_SSLROOTCERT"])
    bootstrap = bootstrap_secret(aws_client("secretsmanager"), BOOTSTRAP)
    dsn = database_url(bootstrap, HOST, str(ca_path)).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    parameters = conninfo_to_dict(dsn)
    require(
        parameters.get("host") == HOST
        and parameters.get("dbname") == DATABASE
        and parameters.get("user") == "marathon_bootstrap"
        and parameters.get("sslmode") == "verify-full"
        and parameters.get("sslrootcert") == str(ca_path),
        "tls_dsn_binding",
    )
    parameters.update(
        connect_timeout="5",
        options="-c lock_timeout=5000 -c statement_timeout=120000 "
        "-c idle_in_transaction_session_timeout=150000 -c search_path=pg_catalog,marathon,pg_temp",
        application_name="marathon_pipeline_migration",
    )
    bounded_dsn = make_conninfo(**parameters)
    with psycopg.connect(bounded_dsn, autocommit=True) as connection:
        require(connection.info.server_version // 10000 == 17, "postgres_17_required")
        require(
            connection.execute("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()").fetchone()
            == (True,),
            "tls_session_required",
        )
        privacy = dict(
            connection.execute(
                "SELECT name,setting FROM pg_settings WHERE name IN "
                "('log_statement','log_min_error_statement','log_min_duration_statement',"
                "'log_min_duration_sample','log_parameter_max_length_on_error')"
            ).fetchall()
        )
        require(
            privacy
            == {
                "log_statement": "none",
                "log_min_error_statement": "panic",
                "log_min_duration_statement": "-1",
                "log_min_duration_sample": "-1",
                "log_parameter_max_length_on_error": "0",
            },
            "database_log_privacy_required",
        )
        result = pipeline.migrate(core, connection, Path("/app/release"), bounded_dsn)
    if result["applied"]:
        require(
            EVIDENCE_KEYS <= set(result) and all(result[k] is True for k in EVIDENCE_KEYS),
            "migration_readback_failed",
        )
    return {"pipelineMigrationCompleted": True, "imageDigest": image, **result}


def safe_value(name: str, value: Any) -> bool:
    if name in EVIDENCE_KEYS:
        return type(value) is bool
    if name in {"fromRevision", "toRevision"}:
        return isinstance(value, str) and re.fullmatch(r"[0-9]{4}", value) is not None
    if name == "applied":
        return isinstance(value, list) and all(
            isinstance(v, str) and re.fullmatch(r"[0-9]{4}", v) for v in value
        )
    if name == "imageDigest":
        return isinstance(value, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None
    return name == "pipelineMigrationCompleted" and value is True


def main() -> int:
    # A one-off process: silence library output before any SDK import or secret read.
    logging.disable(logging.CRITICAL)
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            result = run()
        print(json.dumps({k: v for k, v in result.items() if safe_value(k, v)}, sort_keys=True))
        return 0
    except BaseException as error:
        evidence = getattr(error, "evidence", {})
        safe = (
            {k: v for k, v in evidence.items() if k in EVIDENCE_KEYS and type(v) is bool}
            if isinstance(evidence, dict)
            else {}
        )
        text = str(error)
        if type(error).__name__ == "MigrationFailure" and text in LABELS:
            label = text
        elif isinstance(error, ValueError) and re.fullmatch(r"[a-z0-9_]{1,80}", text):
            label = text
        else:
            label = "pipeline_migration_failed_inspect_without_retry"
        print(
            json.dumps(
                {"pipelineMigrationCompleted": False, "label": label, **safe}, sort_keys=True
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
