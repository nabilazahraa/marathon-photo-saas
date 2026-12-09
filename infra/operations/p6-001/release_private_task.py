"""Combined release: reuse the image's private Phase 3 transport for 0026 -> 0024.

Adapted from phase4_private_task. Differences: migrate mode only; the release image
digest arrives inside the sealed, bootstrap-keyed request instead of a constant; a
release-specific AAD; the API revision must be newer than the running revision 4.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import logging
import re
import signal
import sys
import time
import types
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ACCOUNT = "089296488629"
REGION = "us-east-1"
INSTANCE = "marathonphotodev-database-v1"
HOST = INSTANCE + ".cuzqu6ogwmuq.us-east-1.rds.amazonaws.com"
BOOTSTRAP = f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:marathon-photo/dev/bootstrap-KmiLeD"
RUNNING_REVISION = 4
AAD = b"P6_RELEASE_V1|089296488629|us-east-1|marathonphotodev-database-v1"
STEP = "private.transport"


def require(value, label):
    if not value:
        raise ValueError(label)


def inventory(root):
    paths = sorted(
        p
        for p in (root / "db/migrations").rglob("*")
        if p.is_file() and p.suffix in {".sql", ".py"} and "__pycache__" not in p.parts
    )
    paths += [root / "alembic.ini", root / "docs/database/baseline-sha256.json"]
    values = {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
    }
    return hashlib.sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def validate(request, manifest):
    fields = {
        "manifest",
        "approval",
        "mode",
        "task",
        "notBefore",
        "expires",
        "nonce",
        "inventory",
        "core",
        "backup",
        "quiescentAt",
        "image",
        "imageConfig",
    }
    require(set(request) == fields and request["mode"] == "migrate", "request_fields")
    require(
        request["manifest"] == manifest and re.fullmatch(r"[0-9a-f]{64}", manifest),
        "manifest_binding",
    )
    require(re.fullmatch(r"P6-001-[A-Z0-9-]{8,100}", request["approval"]), "owner_approval_binding")
    require(re.fullmatch(r"[0-9a-f]{32}", request["nonce"]), "request_nonce")
    now = time.time()
    require(
        type(request["notBefore"]) is int
        and type(request["expires"]) is int
        and request["notBefore"] <= now <= request["expires"]
        and 0 < request["expires"] - request["notBefore"] <= 920,
        "request_freshness",
    )
    require(
        type(request["quiescentAt"]) is int and 0 <= now - request["quiescentAt"] < 300,
        "quiescent_window_expired",
    )
    require(
        all(re.fullmatch(r"[0-9a-f]{64}", request[k]) for k in ["inventory", "core"]),
        "source_binding",
    )
    require(
        all(re.fullmatch(r"sha256:[0-9a-f]{64}", request[k]) for k in ["image", "imageConfig"]),
        "image_binding_format",
    )
    require(
        request["backup"].startswith(f"arn:aws:rds:{REGION}:{ACCOUNT}:snapshot:rds:{INSTANCE}-"),
        "backup_binding",
    )


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(manifest):
    import os

    from marathon_api.hosted_runtime import aws_client

    old = load("reviewed_private_transport", Path("/app/operators/private_migration_task.py"))
    old.PURPOSES = {INSTANCE: "release_attended"}
    old.aad = lambda target: AAD
    # Fixed bindings apply only inside this one-off process, never the service.
    os.environ["MARATHON_BOOTSTRAP_SECRET_ARN"] = BOOTSTRAP
    os.environ["MARATHON_MIGRATION_TARGET"] = INSTANCE
    original_decrypt = old.decrypt_request
    state = {}

    def decrypt(encoded, password, target):
        require(len(encoded) <= 4096 and target == INSTANCE, "request_size")
        payload = original_decrypt(encoded, password, target)
        validate(payload, manifest)
        state.update(payload)
        payload.update(
            task_source_sha256=hashlib.sha256(Path(old.__file__).read_bytes()).hexdigest(),
            core_sha256=payload["core"],
        )
        return payload

    old.decrypt_request = decrypt

    def validate_request(payload, **bindings):
        require(
            bindings["bootstrap_arn"] == BOOTSTRAP
            and hashlib.sha256(bindings["core_source"]).hexdigest() == payload["core"],
            "image_source_binding",
        )
        payload.update(
            target_arn=f"arn:aws:rds:{REGION}:{ACCOUNT}:db:{INSTANCE}",
            resource_id="db-PGGQDMOTSYEX3J4E4QDKCEC3AA",
            endpoint=HOST,
        )

    old.validate_request = validate_request

    def verify_metadata(metadata, payload):
        require(
            metadata["Cluster"] == f"arn:aws:ecs:{REGION}:{ACCOUNT}:cluster/marathon-photo-dev"
            and metadata["Family"] == "marathon-photo-dev-api"
            and int(metadata["Revision"]) > RUNNING_REVISION
            and payload["task"]
            == (
                f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/"
                f"{metadata['Family']}:{metadata['Revision']}"
            ),
            "task_binding",
        )
        containers = [c for c in metadata["Containers"] if c["Name"] == "api"]
        require(
            len(containers) == 1
            and containers[0]["Image"]
            == f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/marathon-photo-dev-api@{state['image']}"
            and containers[0]["ImageID"] in {state["image"], state["imageConfig"]},
            "image_binding",
        )

    old.verify_ecs_binding = verify_metadata

    def prepare(root, target):
        from marathon_api.initialize_hosted import verify_bootstrap_sources, verify_release

        require(inventory(root) == state["inventory"], "release_inventory_binding")
        verify_release(root)
        verify_bootstrap_sources(root)
        return {"source_hashes": {}}

    def operate(connection, root, dsn):
        global STEP
        STEP = "private.database"
        db = aws_client("rds").describe_db_instances(DBInstanceIdentifier=INSTANCE)["DBInstances"][
            0
        ]
        require(
            db["DeletionProtection"] is True
            and db["BackupRetentionPeriod"] >= 1
            and 0 <= time.time() - db["LatestRestorableTime"].timestamp() < 900,
            "database_pitr_binding",
        )
        require(
            connection.execute("SHOW log_min_messages").fetchone()[0] in {"fatal", "panic"},
            "database_log_privacy",
        )
        import release_migration

        core = load("reviewed_phase3_core", Path("/app/operators/migrate_0017.py"))
        STEP = "private.migrate"
        return release_migration.migrate(core, connection, root, dsn, state["inventory"])

    def load_core(path):
        old.EVIDENCE_KEYS = {
            "setup_committed",
            "migration_committed",
            "cleanup_completed",
            "catalog_verified",
            "temporary_login_disabled",
            "authority_restored",
        }
        return types.SimpleNamespace(prepare=prepare, migrate_existing=operate)

    old.load_core = load_core
    result = old.run()
    result.pop("private_migration_completed")
    result.pop("restore_rehearsal")
    return result


def main(manifest):
    logging.disable(logging.CRITICAL)

    def terminate(signum, frame):
        raise SystemExit("private_task_terminated")

    signal.signal(signal.SIGTERM, terminate)
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            result = run(manifest)
        print(json.dumps({"releasePrivateCompleted": True, **result}, sort_keys=True))
    except BaseException as error:
        evidence = getattr(error, "evidence", {})
        safe = (
            {
                k: v
                for k, v in evidence.items()
                if k
                in {
                    "setup_committed",
                    "migration_committed",
                    "cleanup_completed",
                    "catalog_verified",
                    "temporary_login_disabled",
                    "authority_restored",
                }
                and type(v) is bool
            }
            if isinstance(evidence, dict)
            else {}
        )
        code = getattr(error, "sqlstate", None) or getattr(
            sys.modules.get("release_migration"), "LAST_SQLSTATE", None
        )
        if code not in {
            "42501",
            "23505",
            "40001",
            "40P01",
            "55P03",
            "08006",
            "08001",
            "57P01",
            "42703",
            "42P01",
            "DatabaseError",
        }:
            name = type(error).__name__
            code = (
                name
                if name
                in {
                    "ReadTimeoutError",
                    "ConnectTimeoutError",
                    "EndpointConnectionError",
                    "ParamValidationError",
                }
                else "GuardRejected"
                if isinstance(error, ValueError)
                else "PrivateTransportError"
            )
        response = getattr(error, "response", {})
        aws_code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
        if aws_code in {
            "AccessDenied",
            "AccessDeniedException",
            "ExpiredToken",
            "ExpiredTokenException",
            "ResourceNotFoundException",
            "ThrottlingException",
        }:
            code = aws_code
        print(
            json.dumps(
                {
                    "releasePrivateCompleted": False,
                    **safe,
                    "diagnostic": {"operation": STEP, "errorCode": code},
                },
                sort_keys=True,
            )
        )
        raise SystemExit(1) from None
