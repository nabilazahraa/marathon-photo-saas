"""Exact-source, authenticated private ECS entry point for reviewed Alembic 0017.

Only a newly reviewed immutable initializer image containing the approved 0017
release can run this operation. Restore rehearsal and original migration are
different owner approval scopes. No generic SQL, IAM, initialization, rollback,
processing activation, S3 payload fetch or automatic retry is supported.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import logging
import math
import os
import re
import time
import urllib.request
import zlib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from uuid import UUID

ACCOUNT = "089296488629"
REGION = "us-east-1"
DATABASE = "marathon_photo_dev"
ORIGINAL = "marathonphotodev-database-v1"
RESTORE = "marathonphotodev-restore-20261206"
RESTORE_RESOURCE = "db-RHSZMWY5JQCG4G6ZWBAJOWNDHA"
HOST_SUFFIX = ".cuzqu6ogwmuq.us-east-1.rds.amazonaws.com"
SNAPSHOT = (
    f"arn:aws:rds:{REGION}:{ACCOUNT}:snapshot:rds:marathonphotodev-database-v1-2026-12-06-07-08"
)
KEY = f"arn:aws:kms:{REGION}:{ACCOUNT}:key/e133fd5b-ac79-481c-9388-fd26f31aae72"
CLUSTER = f"arn:aws:ecs:{REGION}:{ACCOUNT}:cluster/marathon-photo-dev"
ROLE_PATTERN = (
    rf"arn:aws:sts::{ACCOUNT}:assumed-role/MarathonPhotoDev-Initializer/"
    r"[A-Za-z0-9+=,.@_-]+"
)
PURPOSES = {
    RESTORE: "restore_0017_rehearsal",
    ORIGINAL: "original_0017_migration",
}
EVIDENCE_KEYS = {
    "setup_committed",
    "migration_committed",
    "cleanup_completed",
    "catalog_verified",
    "temporary_login_disabled",
    "authority_restored",
}
BASE_FIELDS = {
    "operation",
    "account",
    "region",
    "instance_id",
    "target_arn",
    "resource_id",
    "endpoint",
    "dbname",
    "snapshot_arn",
    "expires_at",
    "not_before",
    "approval_scope",
    "approval_reference",
    "approved_by",
    "operator_arn",
    "request_id",
    "source_hashes",
    "core_sha256",
    "task_source_sha256",
    "ca_sha256",
    "bootstrap_secret_arn",
    "restore_verified_sha256",
    "target_metadata",
    "task_definition_arn",
    "image_digest",
    "processing_enabled",
    "cleanup_enabled",
}


class CheckError(Exception):
    """Only source-defined fixed labels may be included in this error."""


def require(condition: object, label: str) -> None:
    if not condition:
        raise CheckError(label)


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def finite_number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def hash_value(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def aad(target: str) -> bytes:
    require(target in PURPOSES, "exact_target_required")
    return (f"P3_IN_PLACE_0017_V1|{ACCOUNT}|{REGION}|{target}|{target}{HOST_SUFFIX}").encode()


def decrypt_request(encoded: str, password: str, target: str) -> dict[str, Any]:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    require(isinstance(encoded, str) and len(encoded) <= 32768, "sealed_request_size")
    blob = base64.b64decode(encoded, validate=True)
    require(len(blob) >= 60, "sealed_request_invalid")
    binding = aad(target)
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=blob[:32], info=binding).derive(
        password.encode()
    )
    compressed = AESGCM(key).decrypt(blob[32:44], blob[44:], binding)
    decoder = zlib.decompressobj()
    decoded = decoder.decompress(compressed, 65537)
    require(
        len(decoded) <= 65536
        and decoder.eof
        and not decoder.unused_data
        and not decoder.unconsumed_tail,
        "sealed_request_size",
    )

    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            require(key not in result, "duplicate_request_key")
            result[key] = value
        return result

    payload = json.loads(decoded, object_pairs_hook=unique_keys)
    require(isinstance(payload, dict), "request_object_required")
    return payload


def validate_request(
    payload: dict[str, Any],
    *,
    target: str,
    task_source: bytes,
    core_source: bytes,
    source_hashes: dict[str, str],
    ca_source: bytes,
    bootstrap_arn: str,
    now: float,
) -> None:
    require(target in PURPOSES, "exact_target_required")
    extra = {"rehearsal_verified_sha256", "backup_verified_sha256"} if target == ORIGINAL else set()
    require(set(payload) == BASE_FIELDS | extra, "request_fields_invalid")
    for name, expected in {
        "operation": "private_in_place_0017_v1",
        "account": ACCOUNT,
        "region": REGION,
        "instance_id": target,
        "target_arn": f"arn:aws:rds:{REGION}:{ACCOUNT}:db:{target}",
        "endpoint": target + HOST_SUFFIX,
        "dbname": DATABASE,
        "approval_scope": PURPOSES[target],
        "approved_by": "nabilazahraa",
        "processing_enabled": False,
        "cleanup_enabled": False,
        "bootstrap_secret_arn": bootstrap_arn,
    }.items():
        require(payload.get(name) == expected, "exact_request_binding")
    require(type(payload["processing_enabled"]) is bool, "processing_disabled_required")
    require(type(payload["cleanup_enabled"]) is bool, "cleanup_disabled_required")
    require(
        isinstance(payload["resource_id"], str)
        and re.fullmatch(r"db-[A-Z0-9]{26}", payload["resource_id"]),
        "resource_id_binding",
    )
    if target == RESTORE:
        require(payload["resource_id"] == RESTORE_RESOURCE, "restore_resource_binding")
        require(payload["snapshot_arn"] == SNAPSHOT, "restore_snapshot_binding")
    else:
        require(
            isinstance(payload["snapshot_arn"], str)
            and re.fullmatch(
                rf"arn:aws:rds:{REGION}:{ACCOUNT}:snapshot:"
                r"(?:rds:)?marathonphotodev-database-v1-[A-Za-z0-9-]+",
                payload["snapshot_arn"],
            ),
            "original_backup_binding",
        )
    require(
        hash_value(payload["restore_verified_sha256"])
        and all(hash_value(payload[name]) for name in extra),
        "prior_verification_evidence_binding",
    )
    require(
        payload["task_source_sha256"] == sha256(task_source)
        and payload["core_sha256"] == sha256(core_source)
        and payload["ca_sha256"] == sha256(ca_source)
        and payload["source_hashes"] == source_hashes,
        "exact_source_binding",
    )
    require(
        isinstance(payload["source_hashes"], dict)
        and all(hash_value(value) for value in payload["source_hashes"].values()),
        "source_inventory_invalid",
    )
    start, expiry = payload["not_before"], payload["expires_at"]
    require(
        finite_number(start)
        and finite_number(expiry)
        and now - 3600 <= start <= now + 30
        and now <= expiry <= now + 3600
        and 0 < expiry - start <= 3600,
        "request_freshness",
    )
    require(
        isinstance(payload["approval_reference"], str)
        and re.fullmatch(r"[A-Za-z0-9_.:/-]{8,160}", payload["approval_reference"])
        and not payload["approval_reference"].startswith("PENDING"),
        "owner_approval_reference",
    )
    require(
        isinstance(payload["operator_arn"], str)
        and re.fullmatch(
            rf"arn:aws:(?:iam|sts)::{ACCOUNT}:"
            r"(?:user/[A-Za-z0-9+=,.@_/-]+|assumed-role/[A-Za-z0-9+=,.@_/-]+)",
            payload["operator_arn"],
        ),
        "operator_identity_binding",
    )
    require(str(UUID(str(payload["request_id"]))) == payload["request_id"], "request_id_binding")
    require(
        isinstance(payload["task_definition_arn"], str)
        and re.fullmatch(
            rf"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/"
            r"marathon-photo-dev-initialize:[1-9][0-9]*",
            payload["task_definition_arn"],
        )
        and not payload["task_definition_arn"].endswith(":1"),
        "new_reviewed_task_revision_required",
    )
    require(
        isinstance(payload["image_digest"], str)
        and re.fullmatch(r"sha256:[0-9a-f]{64}", payload["image_digest"]),
        "immutable_image_required",
    )
    metadata = payload["target_metadata"]
    require(isinstance(metadata, dict), "target_metadata_required")
    metadata_expected = {
        "status": "available",
        "engine": "postgres",
        "engine_version": "17.11",
        "publicly_accessible": False,
        "storage_encrypted": True,
        "kms_key_arn": KEY,
        "deletion_protection": True,
        "subnet_group": "marathonphotodev-subnets-v1",
        "security_group_ids": ["sg-06289334fd0b60523"],
        "parameter_group": "marathonphotodev-postgres17-v1",
        "parameter_apply_status": "in-sync",
        "db_instance_class": "db.t4g.micro",
        "allocated_storage": 20,
        "storage_type": "gp3",
        "multi_az": False,
    }
    require(set(metadata) == set(metadata_expected) | {"verified_at"}, "target_metadata_fields")
    require(
        all(
            type(metadata[name]) is type(value) and metadata[name] == value
            for name, value in metadata_expected.items()
        ),
        "private_target_metadata_binding",
    )
    require(
        finite_number(metadata["verified_at"]) and now - 900 <= metadata["verified_at"] <= now + 30,
        "target_metadata_freshness",
    )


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


def verify_ecs_binding(metadata: dict[str, Any], payload: dict[str, Any]) -> None:
    definition = (
        f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/"
        f"{metadata.get('Family')}:{metadata.get('Revision')}"
    )
    require(
        metadata.get("Cluster") == CLUSTER
        and definition == payload["task_definition_arn"]
        and isinstance(metadata.get("TaskARN"), str)
        and re.fullmatch(
            rf"arn:aws:ecs:{REGION}:{ACCOUNT}:task/marathon-photo-dev/[0-9a-f]{{32}}",
            metadata["TaskARN"],
        ),
        "private_ecs_task_binding",
    )
    containers = metadata.get("Containers")
    require(isinstance(containers, list), "ecs_container_binding")
    initializers = [
        item for item in containers if isinstance(item, dict) and item.get("Name") == "initialize"
    ]
    require(len(initializers) == 1, "ecs_container_binding")
    require(initializers[0].get("ImageID") == payload["image_digest"], "ecs_image_binding")


def load_core(core_path: Path) -> Any:
    spec = importlib.util.spec_from_file_location("_private_in_place_0017_core", core_path)
    require(spec is not None and spec.loader is not None, "operator_core_unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run() -> dict[str, bool]:
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from marathon_api.hosted_runtime import aws_client, bootstrap_secret, database_url

    require(
        not any(name.startswith("AWS_ENDPOINT_URL") for name in os.environ), "endpoint_override"
    )
    require(os.environ.get("AWS_DEFAULT_REGION", REGION) == REGION, "region_binding")
    identity = aws_client("sts").get_caller_identity()
    require(
        identity.get("Account") == ACCOUNT
        and re.fullmatch(ROLE_PATTERN, str(identity.get("Arn", ""))),
        "private_initializer_role",
    )
    target = os.environ.get("MARATHON_MIGRATION_TARGET", RESTORE)
    require(target in PURPOSES, "exact_target_required")
    bootstrap_arn = os.environ["MARATHON_BOOTSTRAP_SECRET_ARN"]
    require(
        bootstrap_arn.startswith(f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:"),
        "bootstrap_secret_account_binding",
    )
    bootstrap = bootstrap_secret(aws_client("secretsmanager"), bootstrap_arn)
    payload = decrypt_request(
        os.environ["MARATHON_MIGRATION_SEALED"], bootstrap["password"], target
    )
    root = Path("/app/release")
    own_path = Path(__file__).resolve()
    core_path = own_path.with_name("migrate_0017.py")
    ca_path = Path(os.environ["MARATHON_DB_SSLROOTCERT"])
    own_source, core_source, ca_source = (
        own_path.read_bytes(),
        core_path.read_bytes(),
        ca_path.read_bytes(),
    )
    require(payload.get("task_source_sha256") == sha256(own_source), "task_source_binding")
    require(payload.get("core_sha256") == sha256(core_source), "core_source_binding")
    core = load_core(core_path)
    prepared = core.prepare(root, target)
    validate_request(
        payload,
        target=target,
        task_source=own_source,
        core_source=core_source,
        source_hashes=prepared["source_hashes"],
        ca_source=ca_source,
        bootstrap_arn=bootstrap_arn,
        now=time.time(),
    )
    verify_ecs_binding(ecs_metadata(), payload)
    host = payload["endpoint"]
    # The existing task environment remains bound to the original database.
    # A sealed restore request chooses only the exact separately approved copy.
    require(
        os.environ["MARATHON_DB_HOST"] == ORIGINAL + HOST_SUFFIX, "original_environment_binding"
    )
    if target == ORIGINAL:
        instance = aws_client("rds").describe_db_instances(DBInstanceIdentifier=ORIGINAL)[
            "DBInstances"
        ][0]
        require(
            instance["DBInstanceArn"] == payload["target_arn"]
            and instance["DbiResourceId"] == payload["resource_id"]
            and instance["Endpoint"]["Address"] == host
            and instance["Endpoint"]["Port"] == 5432
            and instance["DBName"] == DATABASE
            and instance["DBInstanceStatus"] == "available"
            and instance["PubliclyAccessible"] is False
            and instance["StorageEncrypted"] is True
            and instance["KmsKeyId"] == KEY,
            "live_original_resource_binding",
        )
    dsn = database_url(bootstrap, host, str(ca_path)).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    parameters = conninfo_to_dict(dsn)
    require(
        parameters.get("host") == host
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
        application_name="marathon_in_place_0017",
    )
    bounded_dsn = make_conninfo(**parameters)
    with psycopg.connect(bounded_dsn, autocommit=True) as connection:
        require(connection.info.server_version == 170011, "exact_postgres_version")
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
        evidence = core.migrate_existing(connection, root, bounded_dsn)
    require(
        set(evidence) == EVIDENCE_KEYS and all(value is True for value in evidence.values()),
        "migration_readback_failed",
    )
    return {"private_migration_completed": True, "restore_rehearsal": target == RESTORE, **evidence}


def main() -> int:
    # This is a dedicated one-off process. Suppress all library output before any
    # SDK import or secret resolution; final output contains only fixed labels/bools.
    logging.disable(logging.CRITICAL)
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            result = run()
        print(json.dumps(result, sort_keys=True))
        return 0
    except BaseException as error:
        evidence = getattr(error, "evidence", {})
        safe_evidence = (
            {
                name: value
                for name, value in evidence.items()
                if name in EVIDENCE_KEYS and type(value) is bool
            }
            if isinstance(evidence, dict)
            else {}
        )
        migration_labels = {
            "migration_cleanup_pending_inspect_without_retry",
            "function_authority_restore_pending_inspect_without_retry",
            "migration_stopped_inspect_without_retry",
            "required_function_grant_authority_unavailable",
        }
        label = "private_migration_failed_inspect_without_retry"
        migration_failure = (
            type(error).__name__ == "MigrationFailure"
            and set(safe_evidence) == EVIDENCE_KEYS
            and str(error) in migration_labels
        )
        if isinstance(error, CheckError) or migration_failure:
            label = str(error)
        print(
            json.dumps(
                {"private_migration_completed": False, "label": label, **safe_evidence},
                sort_keys=True,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
