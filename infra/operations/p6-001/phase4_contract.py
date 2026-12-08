"""Hash/approval and private-session primitives for the single Phase 4 operation."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import subprocess
import time
import zlib
from pathlib import Path

ACCOUNT = "089296488629"
REGION = "us-east-1"
OPERATOR = f"arn:aws:iam::{ACCOUNT}:role/MarathonPhotoDevDeploymentOperator"
IMAGE = "sha256:fffaa244ae134b9ff13d35869ac0bdc5266ffabf9051b1e0479e7e69ad2438ea"
CONFIG_DIGEST = "sha256:495c9d50fe515d988df7eea1761e5050ecd0fa0f0aef1f2fbd37946b47b51a01"
REPOSITORY = "marathon-photo-dev-api"
IMAGE_URI = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{REPOSITORY}@{IMAGE}"
WEB = "https://marathon-photo-dev-web.amplify.app"
API = "https://avz7w6ob2i.execute-api.us-east-1.amazonaws.com"
ROOT = Path(__file__).resolve().parents[3]
DIRECTORY = Path(__file__).resolve().parent


def require(value, label):
    if not value:
        raise ValueError(label)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def verify_package(path):
    raw = path.read_bytes()
    manifest = json.loads(raw)
    require(manifest["account"] == ACCOUNT and manifest["region"] == REGION, "manifest_target")
    for name, expected in manifest["filesSha256"].items():
        file = (ROOT / name).resolve()
        require(file.is_relative_to(ROOT) and file.is_file(), "package_path")
        require(sha(file.read_bytes()) == expected, "package_hash_mismatch")
    return manifest, sha(raw)


def approval(manifest_path, approval_path):
    """An owner supplies this detached record after approving the frozen manifest."""
    manifest, digest = verify_package(manifest_path)
    value = json.loads(approval_path.read_bytes())
    require(
        set(value) == {"manifestSha256", "reference", "approvedBy", "approvedHead", "gate"},
        "approval_fields",
    )
    require(
        value["manifestSha256"] == digest and value["gate"] == "production_aws", "approval_manifest"
    )
    require(value["approvedBy"] in {"nabilazahraa", "Shaheer Tariq"}, "approval_owner")
    require(re.fullmatch(r"[0-9a-f]{40}", value["approvedHead"] or ""), "approval_head")
    require(
        re.fullmatch(r"P6-001-[A-Z0-9-]{8,100}", value["reference"] or "") is not None,
        "approval_reference",
    )
    merged = subprocess.run(
        ["git", "merge-base", "--is-ancestor", value["approvedHead"], "origin/main"],
        cwd=ROOT,
        capture_output=True,
    )
    require(merged.returncode == 0, "human_merge_required")
    for relative, expected in {
        manifest_path.resolve().relative_to(ROOT).as_posix(): digest,
        **manifest["filesSha256"],
    }.items():
        committed = subprocess.run(
            ["git", "show", value["approvedHead"] + ":" + relative],
            cwd=ROOT,
            capture_output=True,
        )
        require(
            committed.returncode == 0 and sha(committed.stdout) == expected,
            "approved_head_package_mismatch",
        )
    # The manifest hashes all executable bytes. The exact-head owner decision and
    # human merge must also be recorded on the PR before executing this record.
    return manifest, digest, value


def session(profile):
    import boto3
    from botocore.config import Config

    logging.disable(logging.CRITICAL)
    require(not any(n.startswith("AWS_ENDPOINT_URL") for n in os.environ), "endpoint_override")
    p = subprocess.run(
        ["aws", "configure", "export-credentials", "--profile", profile, "--format", "process"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    require(p.returncode == 0, "private_authentication_required")
    c = json.loads(p.stdout)
    result = boto3.Session(
        aws_access_key_id=c["AccessKeyId"],
        aws_secret_access_key=c["SecretAccessKey"],
        aws_session_token=c["SessionToken"],
        region_name=REGION,
    )
    config = Config(
        ignore_configured_endpoint_urls=True,
        connect_timeout=5,
        read_timeout=30,
        retries={"max_attempts": 0},
    )
    identity = result.client("sts", config=config).get_caller_identity()
    require(identity["Account"] == ACCOUNT, "account_binding")
    return result, config, identity


def operator_session(profile):
    import boto3

    result, config, identity = session(profile)
    if not re.fullmatch(
        rf"arn:aws:sts::{ACCOUNT}:assumed-role/MarathonPhotoDevDeploymentOperator/[A-Za-z0-9+=,.@_-]+",
        identity["Arn"],
    ):
        c = result.client("sts", config=config).assume_role(
            RoleArn=OPERATOR, RoleSessionName="P6Phase4Approved", DurationSeconds=3600
        )["Credentials"]
        result = boto3.Session(
            aws_access_key_id=c["AccessKeyId"],
            aws_secret_access_key=c["SecretAccessKey"],
            aws_session_token=c["SessionToken"],
            region_name=REGION,
        )
    return result, config


def seal(value, password):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    salt, nonce = secrets.token_bytes(32), secrets.token_bytes(12)
    aad = b"P6_PHASE4_V1|089296488629|us-east-1|marathonphotodev-database-v1"
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=aad).derive(password.encode())
    return base64.b64encode(
        salt + nonce + AESGCM(key).encrypt(nonce, zlib.compress(canonical(value), 9), aad)
    ).decode()


def private_request(manifest_hash, record, mode, task_definition, **private):
    require(mode in {"migrate", "forwarding"}, "private_mode")
    return {
        "manifest": manifest_hash,
        "approval": record["reference"],
        "mode": mode,
        "task": task_definition,
        "notBefore": int(time.time()) - 10,
        "expires": int(time.time()) + 900,
        "nonce": secrets.token_hex(16),
        **private,
    }


class OperationFailure(Exception):
    """Internal sanitized diagnostic; independent of optional launcher modules."""

    def __init__(self, label, code):
        self.label, self.code = label, code
        super().__init__("prerequisites_operation_failed")

    def report(self):
        return {"operation": self.label, "errorCode": self.code}


def safe_main(main):
    logging.disable(logging.CRITICAL)
    try:
        main()
    except BaseException as error:
        if isinstance(error, OperationFailure):
            print(
                json.dumps(
                    {
                        "completed": False,
                        "label": "prerequisites_operation_failed",
                        **error.report(),
                    }
                )
            )
            raise SystemExit(1) from None
        label = (
            str(error)
            if isinstance(error, ValueError) and re.fullmatch(r"[a-z0-9_]+", str(error))
            else "operation_stopped_inspect_without_retry"
        )
        print(json.dumps({"completed": False, "label": label}))
        raise SystemExit(1) from None
