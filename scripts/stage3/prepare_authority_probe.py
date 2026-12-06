"""Offline authority-probe approval packet and reusable in-memory request builder.

No AWS client, secret read, ECS submission or SQL is performed by this program.
An owner-approved launcher supplies fresh exact RDS metadata, the existing secret
ARN/password and operator identity to build_overrides; credentials are never saved.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import secrets
import time
import zlib
from pathlib import Path
from typing import Any

PROBE_PATH = Path(__file__).with_name("private_authority_probe.py")
TASK = "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-initialize:1"
NETWORK = {
    "awsvpcConfiguration": {
        "subnets": ["subnet-034ff821b07720017", "subnet-0d0d1a6adf9478a20"],
        "securityGroups": ["sg-0d63edd776e333aa7"],
        "assignPublicIp": "DISABLED",
    },
}


def probe_module() -> Any:
    spec = importlib.util.spec_from_file_location("_private_authority_probe", PROBE_PATH)
    if spec is None or spec.loader is None:
        raise ValueError("probe_source_unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_payload(
    metadata: dict[str, Any],
    receipt_bytes: bytes,
    *,
    bootstrap_arn: str,
    approval_reference: str,
    operator_arn: str,
    now: float | None = None,
) -> dict[str, Any]:
    """Translate only an independently read exact restore into a source-bound request."""
    module = probe_module()
    current = time.time() if now is None else now
    receipt = json.loads(receipt_bytes)
    needed = {
        "restore_verified",
        "schema_0016",
        "source_roles_rls_grants_preserved",
        "runtime_logins_verified",
        "synthetic_fixtures_restored",
        "select_only_sessions",
        "source_unchanged_during_verification",
    }
    module.require(
        isinstance(receipt, dict)
        and isinstance(receipt.get("checks"), dict)
        and all(receipt["checks"].get(name) is True for name in needed),
        "restore_verification_receipt",
    )
    module.require(
        metadata["DBInstanceIdentifier"] == module.TARGET
        and metadata["DBInstanceArn"] == module.ARN
        and metadata["DbiResourceId"] == module.RESOURCE
        and metadata["Endpoint"]["Address"] == module.HOST
        and metadata["Endpoint"]["Port"] == 5432
        and metadata["DBName"] == "marathon_photo_dev",
        "exact_restore_metadata",
    )
    parameters = metadata["DBParameterGroups"]
    module.require(len(parameters) == 1, "parameter_group_binding")
    payload = {
        "operation": "read_only_restore_authority_probe_v1",
        "account": module.ACCOUNT,
        "region": module.REGION,
        "target_arn": module.ARN,
        "resource_id": module.RESOURCE,
        "endpoint": module.HOST,
        "snapshot_arn": module.SNAPSHOT,
        "approval_scope": "restore_select_only_authority_probe",
        "source_sha256": hashlib.sha256(PROBE_PATH.read_bytes()).hexdigest(),
        "approval_reference": approval_reference,
        "operator_arn": operator_arn,
        "expires_at": current + 900,
        "not_before": current,
        "restore_receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
        "bootstrap_secret_arn": bootstrap_arn,
        "target_metadata": {
            "status": metadata["DBInstanceStatus"],
            "engine": metadata["Engine"],
            "engine_version": metadata["EngineVersion"],
            "publicly_accessible": metadata["PubliclyAccessible"],
            "storage_encrypted": metadata["StorageEncrypted"],
            "kms_key_arn": metadata["KmsKeyId"],
            "deletion_protection": metadata["DeletionProtection"],
            "subnet_group": metadata["DBSubnetGroup"]["DBSubnetGroupName"],
            "security_group_ids": sorted(
                item["VpcSecurityGroupId"] for item in metadata["VpcSecurityGroups"]
            ),
            "parameter_group": parameters[0]["DBParameterGroupName"],
            "parameter_apply_status": parameters[0]["ParameterApplyStatus"],
            "verified_at": current,
        },
    }
    module.validate_request(payload, PROBE_PATH.read_bytes(), current)
    return payload


def build_overrides(payload: dict[str, Any], password: str) -> dict[str, Any]:
    """Create one encrypted, compact ECS override in memory; never write its value."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    module = probe_module()
    source = PROBE_PATH.read_bytes()
    module.validate_request(payload, source, time.time())
    salt, nonce = secrets.token_bytes(32), secrets.token_bytes(12)
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=module.AAD).derive(
        password.encode()
    )
    plaintext = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    sealed = base64.b64encode(
        salt
        + nonce
        + AESGCM(key).encrypt(
            nonce,
            zlib.compress(plaintext, 9),
            module.AAD,
        )
    ).decode()
    encoded_source = base64.b64encode(zlib.compress(source, 9)).decode()
    command = (
        "import base64,zlib;SOURCE=zlib.decompress(base64.b64decode('"
        + encoded_source
        + "')).decode();exec(compile(SOURCE,'private_authority_probe.py','exec'))"
    )
    overrides = {
        "containerOverrides": [
            {
                "name": "initialize",
                "command": ["-c", command],
                "environment": [{"name": "MARATHON_AUTHORITY_SEALED", "value": sealed}],
            }
        ]
    }
    module.require(
        len(json.dumps(overrides, separators=(",", ":")).encode()) <= 8192,
        "ecs_override_size",
    )
    return overrides


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        args.output.mkdir(parents=True, exist_ok=False)
        source = PROBE_PATH.read_bytes()
        report = {
            "operation": "read_only_restore_authority_probe_v1",
            "owner_approval_required": True,
            "approval_recorded": False,
            "target": "marathonphotodev-restore-20261206",
            "task_definition": TASK,
            "network": NETWORK,
            "source_sha256": hashlib.sha256(source).hexdigest(),
            "preparer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "sql_mode": "SELECT_only_read_only_transaction",
            "aws_calls_performed": False,
            "ecs_task_submitted": False,
            "credentials_recorded": False,
            "run_scope": [
                "fresh_exact_restore_and_existing_task_definition_readbacks",
                "existing_bootstrap_secret_in_memory_only",
                "one_private_existing_initializer_task_with_source_bound_envelope",
                "sanitized_task_exit_and_authority_booleans_readback",
            ],
            "excluded": [
                "role_or_function_changes",
                "migration",
                "original_database_sql",
                "rds_restore_delete",
                "iam",
                "processing_activation",
                "automatic_retry",
            ],
        }
        content = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
        (args.output / "approval-manifest.json").write_bytes(content)
        manifest_hash = hashlib.sha256(content).hexdigest()
        (args.output / "approval-manifest.sha256").write_text(
            manifest_hash + "\n", encoding="ascii"
        )
        print(json.dumps({"offline_probe_packet_prepared": True, "manifest_sha256": manifest_hash}))
        return 0
    except Exception:
        print(
            json.dumps(
                {"offline_probe_packet_prepared": False, "label": "probe_preparation_failed"}
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
