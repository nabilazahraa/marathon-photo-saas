"""Private SELECT-only restore verification; exact sealed metadata, existing roles."""

import base64
import hashlib
import json
import os
import re
import time
import zlib
from pathlib import Path
from uuid import UUID

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from marathon_api.hosted_runtime import aws_client, bootstrap_secret, login_secret

ACCOUNT = "089296488629"
REGION = "us-east-1"
TARGET = "marathonphotodev-restore-20261206"
TARGET_ARN = f"arn:aws:rds:{REGION}:{ACCOUNT}:db:{TARGET}"
RESOURCE_ID = "db-RHSZMWY5JQCG4G6ZWBAJOWNDHA"
ENDPOINT = "marathonphotodev-restore-20261206.cuzqu6ogwmuq.us-east-1.rds.amazonaws.com"
SNAPSHOT = (
    f"arn:aws:rds:{REGION}:{ACCOUNT}:snapshot:rds:marathonphotodev-database-v1-2026-12-06-07-08"
)
KEY_ARN = f"arn:aws:kms:{REGION}:{ACCOUNT}:key/e133fd5b-ac79-481c-9388-fd26f31aae72"
AAD = f"P3_RESTORE_VERIFY_V2|{ACCOUNT}|{REGION}|{TARGET}|{SNAPSHOT}".encode()


class CheckError(Exception):
    """Contains only a source-defined diagnostic label."""


def require(condition, label):
    if not condition:
        raise CheckError(label)


def validate_request(payload, source, now):
    require(payload.get("source_sha256") == hashlib.sha256(source).hexdigest(), "source_binding")
    for field, expected in {
        "account": ACCOUNT,
        "region": REGION,
        "target_arn": TARGET_ARN,
        "snapshot_arn": SNAPSHOT,
        "resource_id": RESOURCE_ID,
        "endpoint": ENDPOINT,
    }.items():
        require(payload.get(field) == expected, "exact_restore_binding")
    for field in ("restore_evidence_sha256", "task_source_sha256"):
        require(
            bool(re.fullmatch(r"[0-9a-f]{64}", str(payload.get(field, "")))), "evidence_binding"
        )
    expires, observed = payload.get("expires_at"), payload.get("metadata_verified_at")
    require(type(expires) in (int, float) and now <= expires <= now + 3600, "request_fresh")
    require(type(observed) in (int, float) and now - 3600 <= observed <= now + 60, "metadata_fresh")
    approval = str(payload.get("approval_reference", ""))
    require(
        bool(re.fullmatch(r"[A-Za-z0-9_.:/-]{8,160}", approval))
        and not approval.startswith("PENDING"),
        "approval_reference",
    )
    for field in ("organization_id", "event_id"):
        require(str(UUID(str(payload.get(field)))) == payload[field], "fixture_binding")
    return ENDPOINT


def run(source):
    identity = aws_client("sts").get_caller_identity()
    require(
        identity["Account"] == ACCOUNT
        and bool(
            re.fullmatch(
                rf"arn:aws:sts::{ACCOUNT}:assumed-role/MarathonPhotoDev-Initializer/[A-Za-z0-9+=,.@_-]+",
                identity["Arn"],
            )
        ),
        "private_initializer_role",
    )
    secrets = aws_client("secretsmanager")
    bootstrap = bootstrap_secret(secrets, os.environ["MARATHON_BOOTSTRAP_SECRET_ARN"])
    encoded = os.environ["MARATHON_RESTORE_SEALED"]
    require(len(encoded) <= 16384, "request_size")
    blob = base64.b64decode(encoded, validate=True)
    require(len(blob) >= 60, "sealed_request")
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=blob[:32], info=AAD).derive(
        bootstrap["password"].encode()
    )
    compressed = AESGCM(key).decrypt(blob[32:44], blob[44:], AAD)
    decoder = zlib.decompressobj()
    decoded = decoder.decompress(compressed, 8193)
    require(
        len(decoded) <= 8192
        and decoder.eof
        and not decoder.unused_data
        and not decoder.unconsumed_tail,
        "request_size",
    )
    payload = json.loads(decoded)
    require(isinstance(payload, dict), "request_object")
    host = validate_request(payload, source, time.time())
    task_source = globals().get("TASK_SOURCE")
    require(
        isinstance(task_source, str)
        and hashlib.sha256(task_source.encode()).hexdigest() == payload["task_source_sha256"],
        "task_source_binding",
    )
    task = {}
    exec(compile(task_source, "private_restore_task.py", "exec"), task)
    task["CheckError"] = CheckError
    instance = aws_client("rds").describe_db_instances(
        DBInstanceIdentifier="marathonphotodev-database-v1"
    )["DBInstances"][0]
    source_host = os.environ["MARATHON_DB_HOST"]
    require(
        instance["DBInstanceIdentifier"] == "marathonphotodev-database-v1"
        and instance["DBInstanceArn"]
        == f"arn:aws:rds:{REGION}:{ACCOUNT}:db:marathonphotodev-database-v1"
        and instance["Endpoint"]["Address"] == source_host
        and instance["Endpoint"]["Port"] == 5432
        and instance["DBName"] == "marathon_photo_dev"
        and instance["Engine"] == "postgres"
        and instance["EngineVersion"] == "17.11"
        and instance["PubliclyAccessible"] is False
        and instance["StorageEncrypted"] is True
        and instance["KmsKeyId"] == KEY_ARN
        and source_host != host,
        "original_database_binding",
    )
    credentials = {
        name: login_secret(secrets, os.environ[f"MARATHON_{name.upper()}_SECRET_ARN"], name)
        for name in ("app", "identity", "worker", "public")
    }
    print(json.dumps(task["run"](payload, bootstrap, credentials, source_host, host)))


if __name__ == "__main__":
    try:
        exact_source = globals().get("SOURCE")
        source_bytes = (
            exact_source.encode() if isinstance(exact_source, str) else Path(__file__).read_bytes()
        )
        run(source_bytes)
    except Exception as error:
        print(
            json.dumps(
                {
                    "restore_verified": False,
                    "label": str(error) if isinstance(error, CheckError) else "verification_failed",
                }
            )
        )
        raise SystemExit(1) from None
