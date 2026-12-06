"""0017 rehearsal and original-migration launcher (operator workstation, macOS/Linux).

Default mode is read-only: verifies the CI artifact, the local exact-source
checkout and fresh AWS metadata, then prints the plan. Each AWS mutation needs
its own flag and the owner's approval reference:

  --publish   push the exact CI-built ARM64 API image to the immutable ECR repo
  --register  register a new initializer task revision pinned to that digest
  --snapshot  (original only) manual encrypted snapshot, read back
  --run       submit exactly one private migration task against the target

--target restore (default) rehearses on the restored copy. --target original
reuses the exact rehearsed image digest and task revision (no new publish or
register), and requires the passed rehearsal, a fresh verified snapshot and an
approval reference distinct from the rehearsal's.

Evidence goes to an exclusive .storage directory per target. Uncertain states
stop with a fixed label for attended inspection; nothing is retried automatically.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import time
import zlib
from pathlib import Path
from uuid import uuid4

# Fail at startup, never mid-run: run with `uv run --project apps/api python -I ...`.
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ROOT = Path(__file__).resolve().parents[2]
ACCOUNT, REGION = "089296488629", "us-east-1"
RESTORE = "marathonphotodev-restore-20261206"
ORIGINAL = "marathonphotodev-database-v1"
KMS_KEY = f"arn:aws:kms:{REGION}:{ACCOUNT}:key/e133fd5b-ac79-481c-9388-fd26f31aae72"
RESTORE_SNAPSHOT = (
    f"arn:aws:rds:{REGION}:{ACCOUNT}:snapshot:rds:marathonphotodev-database-v1-2026-12-06-07-08"
)
# Selected once in main() from --target; restore is the default.
TARGET = RESTORE
HOST_SUFFIX = ".cuzqu6ogwmuq.us-east-1.rds.amazonaws.com"
REPOSITORY = "marathon-photo-dev-api"
REGISTRY = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com"
CLUSTER = "marathon-photo-dev"
FAMILY = "marathon-photo-dev-initialize"
BASE_DEFINITION = f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/{FAMILY}:1"
TASK_SUBNETS = ["subnet-034ff821b07720017", "subnet-0d0d1a6adf9478a20"]
TASK_GROUP = "sg-0d63edd776e333aa7"
RESTORE_VERIFIED = ROOT / (
    ".storage/stage3-20261206/operator-implementation/restore-attempt/verified.json"
)
EVIDENCE_ROOT = ROOT / ".storage/stage3-handover-20261206"
EVIDENCE_DIRS = {RESTORE: "rehearsal-0017", ORIGINAL: "original-0017"}
SCOPES = {RESTORE: "restore_0017_rehearsal", ORIGINAL: "original_0017_migration"}
REHEARSAL_RESULT = EVIDENCE_ROOT / "rehearsal-0017/run-result.json"
EVIDENCE = EVIDENCE_ROOT / EVIDENCE_DIRS[RESTORE]
CA = ROOT / "certs/rds-global-bundle.pem"
# Reusing an already published image needs only these migration inputs unchanged;
# the task re-hashes each of them inside the image before connecting.
MIGRATION_INPUTS = (
    "db",
    "docs/database",
    "alembic.ini",
    "certs",
    "docs/exec-plans/p3-rds-bootstrap-guard-hashes.json",
    "scripts/stage3/migrate_0017.py",
    "scripts/stage3/private_migration_task.py",
)
IMAGE_INPUTS = (
    "apps/api",
    "db",
    "docs/database",
    "alembic.ini",
    "certs",
    "docs/exec-plans/p3-rds-bootstrap-guard-hashes.json",
    "scripts/stage3/migrate_0017.py",
    "scripts/stage3/private_migration_task.py",
)
READS = {
    ("sts", "get-caller-identity"),
    ("rds", "describe-db-instances"),
    ("ecs", "describe-task-definition"),
    ("ecs", "describe-tasks"),
    ("ecr", "describe-images"),
    ("ecr", "batch-get-image"),
    ("logs", "get-log-events"),
    ("rds", "describe-db-snapshots"),
}


class Stop(Exception):
    """Fixed label only."""


def require(condition: object, label: str) -> None:
    if not condition:
        raise Stop(label)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def save(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as handle:  # never overwrite evidence
        json.dump(value, handle, indent=2, sort_keys=True)


class Engine:
    def __init__(self, allowed: set[tuple[str, str]]):
        self.allowed = READS | allowed

    def cli(self, service: str, operation: str, *args: str) -> dict:
        require((service, operation) in self.allowed, "operation_not_permitted")
        require(not any(k.startswith("AWS_ENDPOINT_URL") for k in os.environ), "endpoint_override")
        result = subprocess.run(
            [
                "aws",
                service,
                operation,
                *args,
                "--region",
                REGION,
                "--output",
                "json",
                "--no-cli-pager",
                "--cli-connect-timeout",
                "5",
                "--cli-read-timeout",
                "60",
            ],
            capture_output=True,
            text=True,
            timeout=120,
            env=dict(
                os.environ,
                AWS_MAX_ATTEMPTS="1",
                AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true",
                AWS_PAGER="",
                AWS_CLI_AUTO_PROMPT="off",
            ),
        )
        if result.returncode:
            match = re.search(r"An error occurred \(([A-Za-z0-9_.-]+)\)", result.stderr)
            raise Stop(operation.replace("-", "_") + "_" + (match[1] if match else "cli_failed"))
        return json.loads(result.stdout) if result.stdout.strip() else {}


def run(*command: str, stdin: str | None = None) -> str:
    result = subprocess.run(command, capture_output=True, text=True, input=stdin, timeout=1800)
    require(result.returncode == 0, f"{Path(command[0]).name}_failed")
    return result.stdout.strip()


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_artifact(run_id: str, workdir: Path, inputs: tuple[str, ...]) -> dict:
    head = run("git", "-C", str(ROOT), "rev-parse", "HEAD")
    require(
        run("git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no") == "",
        "tracked_tree_not_clean",
    )
    view = json.loads(run("gh", "run", "view", run_id, "--json", "headSha,conclusion,workflowName"))
    built = view.get("headSha", "")
    require(
        view.get("conclusion") == "success" and view.get("workflowName") == "stage3-release",
        "ci_run_binding",
    )
    # The CI build may predate HEAD only if no image input changed since.
    require(
        re.fullmatch(r"[0-9a-f]{40}", built)
        and subprocess.run(
            ["git", "-C", str(ROOT), "merge-base", "--is-ancestor", built, head]
        ).returncode
        == 0
        and run("git", "-C", str(ROOT), "diff", "--name-only", built, head, "--", *inputs) == "",
        "image_inputs_changed_since_ci_build",
    )
    artifacts = workdir / "artifacts"
    if not artifacts.exists():
        run("gh", "run", "download", run_id, "-n", f"stage3-runtime-{built}", "-D", str(artifacts))
    manifest_path = artifacts / "release-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    require(
        manifest["source_commit"] == built and manifest["architecture"] == "linux/arm64",
        "manifest_source_binding",
    )
    run(
        sys.executable,
        str(ROOT / "scripts/stage3/release_artifacts.py"),
        "verify",
        "--artifacts",
        str(artifacts),
        "--manifest-sha256",
        sha(manifest_path),
    )
    return {
        "head": built,
        "manifest": manifest,
        "artifacts": artifacts,
        "manifest_sha256": sha(manifest_path),
    }


def readback(engine: Engine) -> dict:
    identity = engine.cli("sts", "get-caller-identity")
    require(identity["Account"] == ACCOUNT, "account_binding")
    db = engine.cli("rds", "describe-db-instances", "--db-instance-identifier", TARGET)[
        "DBInstances"
    ][0]
    metadata = {
        "status": db["DBInstanceStatus"],
        "engine": db["Engine"],
        "engine_version": db["EngineVersion"],
        "publicly_accessible": db["PubliclyAccessible"],
        "storage_encrypted": db["StorageEncrypted"],
        "kms_key_arn": db["KmsKeyId"],
        "deletion_protection": db["DeletionProtection"],
        "subnet_group": db["DBSubnetGroup"]["DBSubnetGroupName"],
        "security_group_ids": [
            g["VpcSecurityGroupId"] for g in db["VpcSecurityGroups"] if g["Status"] == "active"
        ],
        "parameter_group": db["DBParameterGroups"][0]["DBParameterGroupName"],
        "parameter_apply_status": db["DBParameterGroups"][0]["ParameterApplyStatus"],
        "db_instance_class": db["DBInstanceClass"],
        "allocated_storage": db["AllocatedStorage"],
        "storage_type": db["StorageType"],
        "multi_az": db["MultiAZ"],
        "verified_at": int(time.time()),
    }
    require(
        db["Endpoint"]["Address"] == TARGET + HOST_SUFFIX and db["DBName"] == "marathon_photo_dev",
        "target_endpoint_binding",
    )
    base = engine.cli("ecs", "describe-task-definition", "--task-definition", BASE_DEFINITION)[
        "taskDefinition"
    ]
    require(
        base["status"] == "ACTIVE" and base["runtimePlatform"]["cpuArchitecture"] == "ARM64",
        "base_definition_binding",
    )
    return {"identity": identity, "db": db, "metadata": metadata, "base": base}


def registry_config_digest(engine: Engine, digest: str) -> tuple[str, str]:
    """(platform manifest digest, config digest), following a single-platform index."""
    images = engine.cli(
        "ecr",
        "batch-get-image",
        "--repository-name",
        REPOSITORY,
        "--image-ids",
        f"imageDigest={digest}",
        "--accepted-media-types",
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
    )
    require(not images.get("failures") and len(images.get("images", [])) == 1, "registry_manifest")
    manifest = json.loads(images["images"][0]["imageManifest"])
    if "manifests" in manifest:
        platforms = [
            m
            for m in manifest["manifests"]
            if m.get("platform", {}).get("os") != "unknown"  # skip attestation entries
        ]
        require(
            len(platforms) == 1
            and platforms[0]["platform"].get("architecture") == "arm64"
            and platforms[0]["platform"].get("os") == "linux",
            "registry_platform_binding",
        )
        return registry_config_digest(engine, platforms[0]["digest"])
    config = manifest.get("config", {}).get("digest")
    require(isinstance(config, str), "registry_config_missing")
    return digest, config


def publish(engine: Engine, artifact: dict, tag: str) -> str:
    image_id = artifact["manifest"]["api_image_id"]
    archive = artifact["artifacts"] / "api.docker.tar"
    # The archive hash is verified against the CI manifest; bind its config too.
    with tarfile.open(archive) as bundle:
        member = bundle.extractfile("manifest.json")
        require(member is not None, "archive_manifest_missing")
        entries = json.loads(member.read())
    require(
        len(entries) == 1
        and entries[0]["Config"] == "blobs/sha256/" + image_id.removeprefix("sha256:")
        and entries[0]["RepoTags"] == ["marathon-photo-api:stage3"],
        "archive_config_binding",
    )
    loaded = run("docker", "load", "-i", str(archive))
    require("marathon-photo-api:stage3" in loaded, "image_load_binding")
    remote = f"{REGISTRY}/{REPOSITORY}:{tag}"
    run("docker", "tag", "marathon-photo-api:stage3", remote)
    password = run("aws", "ecr", "get-login-password", "--region", REGION)
    run("docker", "login", "--username", "AWS", "--password-stdin", REGISTRY, stdin=password)
    run("docker", "push", remote)
    images = engine.cli(
        "ecr", "describe-images", "--repository-name", REPOSITORY, "--image-ids", f"imageTag={tag}"
    )["imageDetails"]
    require(len(images) == 1, "registry_readback")
    digest = images[0]["imageDigest"]
    # Docker's containerd store reports a different local ID; prove the registry
    # holds exactly the CI-built image by its config digest.
    platform_digest, config = registry_config_digest(engine, digest)
    require(config == image_id, "registry_config_binding")
    # Pin the arm64 image manifest itself, which ECS reports as the image ID.
    return platform_digest


def register(engine: Engine, base: dict, digest: str) -> str:
    keep = (
        "family",
        "taskRoleArn",
        "executionRoleArn",
        "networkMode",
        "containerDefinitions",
        "requiresCompatibilities",
        "cpu",
        "memory",
        "runtimePlatform",
        "volumes",
    )
    definition = {key: base[key] for key in keep if key in base}
    require(len(definition["containerDefinitions"]) == 1, "single_container_required")
    definition["containerDefinitions"][0]["image"] = f"{REGISTRY}/{REPOSITORY}@{digest}"
    path = EVIDENCE / "register-request.json"
    save(path, definition)
    arn = engine.cli("ecs", "register-task-definition", "--cli-input-json", f"file://{path}")[
        "taskDefinition"
    ]["taskDefinitionArn"]
    require(
        arn.startswith(f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/{FAMILY}:")
        and not arn.endswith(":1"),
        "new_revision_binding",
    )
    return arn


def snapshot(engine: Engine, reference: str) -> dict:
    """Manual encrypted snapshot of the original, read back before migration."""
    require(TARGET == ORIGINAL, "snapshot_original_only")
    name = f"{ORIGINAL}-pre0017-" + time.strftime("%Y%m%d%H%M", time.gmtime())
    save(
        EVIDENCE / "snapshot-intent.json",
        {"utc": utc(), "snapshot_id": name, "approval_reference": reference},
    )
    engine.cli(
        "rds",
        "create-db-snapshot",
        "--db-instance-identifier",
        ORIGINAL,
        "--db-snapshot-identifier",
        name,
        "--tags",
        "Key=purpose,Value=pre-0017-migration",
        f"Key=approval,Value={reference}",
    )
    for _ in range(120):
        found = engine.cli("rds", "describe-db-snapshots", "--db-snapshot-identifier", name)[
            "DBSnapshots"
        ]
        require(len(found) == 1, "snapshot_readback")
        current = found[0]
        if current["Status"] == "available":
            break
        time.sleep(15)
    else:
        raise Stop("snapshot_not_available_inspect_without_retry")
    require(
        current["DBInstanceIdentifier"] == ORIGINAL
        and current["Encrypted"] is True
        and current["KmsKeyId"] == KMS_KEY
        and current["Engine"] == "postgres"
        and current["EngineVersion"] == "17.11"
        and current["SnapshotType"] == "manual",
        "snapshot_binding",
    )
    evidence = {
        "utc": utc(),
        "snapshot_arn": current["DBSnapshotArn"],
        "status": current["Status"],
        "encrypted": True,
        "kms_key_arn": KMS_KEY,
        "created": str(current["SnapshotCreateTime"]),
        "verified_at": int(time.time()),
    }
    save(EVIDENCE / "backup-verified.json", evidence)
    return evidence


def seal(payload: dict, password: str) -> str:
    binding = f"P3_IN_PLACE_0017_V1|{ACCOUNT}|{REGION}|{TARGET}|{TARGET}{HOST_SUFFIX}".encode()
    salt, nonce = os.urandom(32), os.urandom(12)
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=binding).derive(
        password.encode()
    )
    body = zlib.compress(json.dumps(payload, separators=(",", ":")).encode(), 9)
    return base64.b64encode(salt + nonce + AESGCM(key).encrypt(nonce, body, binding)).decode()


def rehearse(
    engine: Engine,
    definition_arn: str,
    digest: str,
    reference: str,
    mark_submitted,
    backup: dict | None = None,
) -> dict:
    definition = engine.cli("ecs", "describe-task-definition", "--task-definition", definition_arn)[
        "taskDefinition"
    ]
    container = definition["containerDefinitions"][0]
    require(container["image"] == f"{REGISTRY}/{REPOSITORY}@{digest}", "revision_image_binding")
    environment = {item["name"]: item["value"] for item in container["environment"]}
    require(
        environment["MARATHON_DB_HOST"] == "marathonphotodev-database-v1" + HOST_SUFFIX,
        "original_environment_binding",
    )
    secret_arn = environment["MARATHON_BOOTSTRAP_SECRET_ARN"]
    secret = json.loads(
        engine.cli("secretsmanager", "get-secret-value", "--secret-id", secret_arn)["SecretString"]
    )
    require(secret["username"] == "marathon_bootstrap", "bootstrap_secret_binding")
    core = load_module("_core_0017", ROOT / "scripts/stage3/migrate_0017.py")
    task = load_module("_task_0017", ROOT / "scripts/stage3/private_migration_task.py")
    state = readback(engine)  # fresh metadata: the task rejects it after 900 s
    now = int(time.time())
    payload = {
        "operation": "private_in_place_0017_v1",
        "account": ACCOUNT,
        "region": REGION,
        "instance_id": TARGET,
        "target_arn": state["db"]["DBInstanceArn"],
        "resource_id": state["db"]["DbiResourceId"],
        "endpoint": TARGET + HOST_SUFFIX,
        "dbname": "marathon_photo_dev",
        "snapshot_arn": RESTORE_SNAPSHOT if TARGET == RESTORE else backup["snapshot_arn"],
        "not_before": now,
        "expires_at": now + 1800,
        "approval_scope": SCOPES[TARGET],
        "approval_reference": reference,
        "approved_by": "nabilazahraa",
        "operator_arn": state["identity"]["Arn"],
        "request_id": str(uuid4()),
        "source_hashes": core.prepare(ROOT, TARGET)["source_hashes"],
        "core_sha256": sha(ROOT / "scripts/stage3/migrate_0017.py"),
        "task_source_sha256": sha(ROOT / "scripts/stage3/private_migration_task.py"),
        "ca_sha256": sha(CA),
        "bootstrap_secret_arn": secret_arn,
        "restore_verified_sha256": sha(RESTORE_VERIFIED),
        "target_metadata": state["metadata"],
        "task_definition_arn": definition_arn,
        "image_digest": digest,
        "processing_enabled": False,
        **(
            {
                "rehearsal_verified_sha256": sha(REHEARSAL_RESULT),
                "backup_verified_sha256": sha(EVIDENCE / "backup-verified.json"),
            }
            if TARGET == ORIGINAL
            else {}
        ),
        "cleanup_enabled": False,
    }
    # Same validation the task performs, before spending the single submission.
    try:
        task.validate_request(
            payload,
            target=TARGET,
            task_source=(ROOT / "scripts/stage3/private_migration_task.py").read_bytes(),
            core_source=(ROOT / "scripts/stage3/migrate_0017.py").read_bytes(),
            source_hashes=payload["source_hashes"],
            ca_source=CA.read_bytes(),
            bootstrap_arn=secret_arn,
            now=time.time(),
        )
    except Exception as error:
        raise Stop("local_request_validation_" + str(error)[:80]) from None
    sealed = seal(payload, secret["password"])
    del secret
    token = str(uuid4())
    request = {
        "cluster": CLUSTER,
        "taskDefinition": definition_arn,
        "launchType": "FARGATE",
        "count": 1,
        "clientToken": token,
        "enableExecuteCommand": False,
        "startedBy": "stage3-0017-" + ("rehearsal" if TARGET == RESTORE else "original"),
        "networkConfiguration": {
            "awsvpcConfiguration": {
                "subnets": TASK_SUBNETS,
                "securityGroups": [TASK_GROUP],
                "assignPublicIp": "DISABLED",
            }
        },
        "overrides": {
            "containerOverrides": [
                {
                    "name": "initialize",
                    "command": ["/app/operators/private_migration_task.py"],
                    "environment": [
                        {"name": "MARATHON_MIGRATION_TARGET", "value": TARGET},
                        {"name": "MARATHON_MIGRATION_SEALED", "value": sealed},
                    ],
                }
            ]
        },
    }
    require(len(json.dumps(request["overrides"]).encode()) <= 8192, "ecs_override_exceeds_limit")
    save(
        EVIDENCE / "run-intent.json",
        {
            "utc": utc(),
            "client_token": token,
            "request_id": payload["request_id"],
            "approval_reference": reference,
            "task_definition_arn": definition_arn,
        },
    )
    request_path = EVIDENCE / "run-request.private.json"  # ciphertext only
    save(request_path, request)
    mark_submitted()
    result = engine.cli("ecs", "run-task", "--cli-input-json", f"file://{request_path}")
    require(not result.get("failures") and len(result.get("tasks", [])) == 1, "task_submission")
    arn = result["tasks"][0]["taskArn"]
    save(EVIDENCE / "run-submitted.json", {"utc": utc(), "task_arn": arn})
    for _ in range(90):
        current = engine.cli("ecs", "describe-tasks", "--cluster", CLUSTER, "--tasks", arn)[
            "tasks"
        ][0]
        if current["lastStatus"] == "STOPPED":
            break
        time.sleep(10)
    else:
        raise Stop("migration_task_still_running_inspect_without_retry")
    log = container["logConfiguration"]["options"]
    stream = log["awslogs-stream-prefix"] + "/initialize/" + arn.rsplit("/", 1)[1]
    events = engine.cli(
        "logs",
        "get-log-events",
        "--log-group-name",
        log["awslogs-group"],
        "--log-stream-name",
        stream,
        "--start-from-head",
        "--limit",
        "50",
    )["events"]
    outcome = None
    for event in events:
        try:
            value = json.loads(event["message"])
        except (TypeError, ValueError):
            continue
        if (
            isinstance(value, dict)
            and "private_migration_completed" in value
            and all(type(v) in (bool, str) for v in value.values())
        ):
            outcome = value
    exit_code = current["containers"][0].get("exitCode")
    save(
        EVIDENCE / "run-result.json",
        {"utc": utc(), "task_arn": arn, "exit_code": exit_code, "outcome": outcome},
    )
    require(outcome is not None, "migration_log_evidence_missing_inspect_without_retry")
    if not (exit_code == 0 and outcome.get("private_migration_completed") is True):
        raise Stop("migration_failed_" + str(outcome.get("label", "unlabelled"))[:100])
    return {"exit_code": exit_code, **outcome}


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--run-id", required=True, help="successful stage3-release CI run")
    parser.add_argument("--approval-reference")
    parser.add_argument("--target", choices=("restore", "original"), default="restore")
    for flag in ("publish", "register", "snapshot", "run"):
        parser.add_argument(f"--{flag}", action="store_true")
    args = parser.parse_args()
    global TARGET, EVIDENCE
    TARGET = ORIGINAL if args.target == "original" else RESTORE
    EVIDENCE = EVIDENCE_ROOT / EVIDENCE_DIRS[TARGET]
    mutating = args.publish or args.register or args.snapshot or args.run
    require(
        not mutating
        or (
            args.approval_reference
            and re.fullmatch(r"[A-Za-z0-9_.:/-]{8,160}", args.approval_reference)
        ),
        "owner_approval_reference",
    )
    require(
        not mutating or not args.approval_reference.upper().startswith("PENDING"),
        "owner_approval_reference_pending",
    )
    # One AWS mutation per invocation keeps metadata fresh and evidence clear.
    require(
        sum((args.publish, args.register, args.snapshot, args.run)) <= 1, "one_step_per_invocation"
    )
    allowed: set[tuple[str, str]] = set()
    if args.register:
        allowed.add(("ecs", "register-task-definition"))
    if args.run:
        allowed |= {("ecs", "run-task"), ("secretsmanager", "get-secret-value")}
    if args.snapshot:
        allowed.add(("rds", "create-db-snapshot"))
    engine = Engine(allowed)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    if TARGET == ORIGINAL:
        artifact = verify_artifact(
            args.run_id, EVIDENCE_ROOT / EVIDENCE_DIRS[RESTORE], MIGRATION_INPUTS
        )
    else:
        artifact = verify_artifact(args.run_id, EVIDENCE, IMAGE_INPUTS)
    state = readback(engine)
    tag = "stage3-" + artifact["head"][:12]
    status_path = EVIDENCE / "status.json"
    status = json.loads(status_path.read_text()) if status_path.exists() else {}
    require(status.get("head", artifact["head"]) == artifact["head"], "evidence_head_mismatch")
    status["head"] = artifact["head"]
    if TARGET == ORIGINAL:
        # Bind the original to exactly what was rehearsed: same CI build, same
        # image digest, same task revision. Never publish or register anew.
        require(not (args.publish or args.register), "original_reuses_rehearsed_image")
        rehearsed = json.loads((EVIDENCE_ROOT / EVIDENCE_DIRS[RESTORE] / "status.json").read_text())
        require(
            rehearsed.get("head") == artifact["head"]
            and isinstance(rehearsed.get("rehearsal"), dict)
            and rehearsed["rehearsal"].get("private_migration_completed") is True,
            "rehearsed_build_required",
        )
        for key in ("image_digest", "task_definition_arn"):
            require(status.get(key, rehearsed[key]) == rehearsed[key], "rehearsed_binding_changed")
            status[key] = rehearsed[key]
        if args.snapshot or args.run:
            intent = json.loads(
                (EVIDENCE_ROOT / EVIDENCE_DIRS[RESTORE] / "run-intent.json").read_text()
            )
            require(
                args.approval_reference != intent["approval_reference"],
                "distinct_original_approval_required",
            )

    def write_status() -> None:
        temporary = status_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(status, indent=2, sort_keys=True))
        temporary.replace(status_path)

    if args.publish:
        require("image_digest" not in status, "already_published_inspect")
        status["image_digest"] = publish(engine, artifact, tag)
        write_status()
    if args.register:
        require(
            "image_digest" in status and "task_definition_arn" not in status,
            "register_order_or_repeat",
        )
        status["task_definition_arn"] = register(engine, state["base"], status["image_digest"])
        write_status()
    if args.snapshot:
        require(
            "task_definition_arn" in status and "backup" not in status, "snapshot_order_or_repeat"
        )
        status["backup"] = snapshot(engine, args.approval_reference)
        write_status()
    if args.run:
        require(
            "task_definition_arn" in status and "rehearsal" not in status,
            "run_order_or_repeat_inspect",
        )
        backup = None
        if TARGET == ORIGINAL:
            # The original needs a passed restore rehearsal and a fresh verified backup.
            prior = json.loads(REHEARSAL_RESULT.read_text())
            require(
                prior.get("exit_code") == 0
                and prior.get("outcome", {}).get("private_migration_completed") is True
                and prior["outcome"].get("restore_rehearsal") is True,
                "passed_rehearsal_required",
            )
            backup_path = EVIDENCE / "backup-verified.json"
            require(backup_path.exists(), "snapshot_step_required_first")
            backup = json.loads(backup_path.read_text())
            age = time.time() - backup["verified_at"]
            require(
                status.get("backup", {}).get("snapshot_arn") == backup["snapshot_arn"]
                and 0 <= age < 6 * 3600,
                "fresh_verified_backup_required",
            )
            live = engine.cli(
                "rds",
                "describe-db-snapshots",
                "--db-snapshot-identifier",
                backup["snapshot_arn"].rsplit(":", 1)[1],
            )["DBSnapshots"]
            require(
                len(live) == 1
                and live[0]["DBSnapshotArn"] == backup["snapshot_arn"]
                and live[0]["Status"] == "available"
                and live[0]["Encrypted"] is True
                and live[0]["KmsKeyId"] == KMS_KEY
                and live[0]["SnapshotType"] == "manual"
                and live[0]["DBInstanceIdentifier"] == ORIGINAL,
                "backup_live_readback",
            )

        def mark_submitted() -> None:
            status["rehearsal"] = "submitted_inspect_before_any_repeat"
            write_status()

        status["rehearsal"] = rehearse(
            engine,
            status["task_definition_arn"],
            status["image_digest"],
            args.approval_reference,
            mark_submitted,
            backup,
        )
        write_status()
    print(
        json.dumps(
            {
                "head": artifact["head"],
                "manifest_sha256": artifact["manifest_sha256"],
                "api_image_id": artifact["manifest"]["api_image_id"],
                "ecr_tag": tag,
                "target_metadata": {
                    k: v for k, v in state["metadata"].items() if k != "verified_at"
                },
                **{k: v for k, v in status.items() if k != "head"},
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Stop as error:
        print(json.dumps({"stopped": str(error)}))
        raise SystemExit(1) from None
