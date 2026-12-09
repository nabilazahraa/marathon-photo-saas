"""Attended combined-release steps for the hosted development stack.

Each step does one thing and stops on the first unexpected state; nothing retries.
Run only under the owner's recorded production_aws decision for this release, with
your own identity (marathon-dev profile) exported into the environment:

    eval "$(aws configure export-credentials --profile marathon-dev --format env)"
    python release_deploy.py --record ../../.tools/release-record.json preflight

Steps, in order (docs/runbooks/p6-001-combined-release-checklist.md):
    preflight
    publish-api --artifacts DIR | publish-worker --artifacts DIR
    changeset STEP, then execute STEP NAME   (STEP: SecurityFoundation, Application,
                                              HostedRuntime:dormant, HostedRuntime:activate,
                                              Processing)
    migrate
    publish-frontend --artifacts DIR

The private record (never committed) holds the approval reference, artifact digests,
the face threshold and the sandbox recipient address. Values are never printed.
"""

from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import json
import lzma
import os
import re
import secrets
import time
import zlib
from pathlib import Path
from typing import Any

import release_templates as templates

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MANIFEST_PATH = HERE / "release" / "release.json"
ACCOUNT = "089296488629"
REGION = "us-east-1"
REPOSITORY = "marathon-photo-dev-api"
TAG = "p6-release-28a3921"
ASSETS = f"cdk-hnb659fds-assets-{ACCOUNT}-{REGION}"
INITIALIZER = f"arn:aws:iam::{ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Initializer"
INSTANCE = "marathonphotodev-database-v1"
AAD = b"P6_RELEASE_V1|089296488629|us-east-1|marathonphotodev-database-v1"
RECORD_FIELDS = {
    "reference",
    "imageDigest",
    "imageConfigDigest",
    "sourceArchiveSha256",
    "workerPackageKey",
    "frontendArchiveSha256",
    "frontendZipSha256",
    "faceMatchThreshold",
    "sandboxRecipientAddress",
}
STEPS = {
    "SecurityFoundation": ("SecurityFoundation", {"RuntimeBoundary": False}),
    "Application": ("Application", {"DemoApiRoleDefaultPolicy5BF8A044": False}),
    # ApiTask is replaced (a new revision; the old one is retained). The service keeps
    # revision 4 until activation.
    "HostedRuntime:dormant": ("HostedRuntime", {"ApiTask": True, "ApiService": False}),
    "HostedRuntime:activate": ("HostedRuntime", {"ApiService": False}),
    "Processing": ("Processing", dict.fromkeys(templates.DELTAS["Processing"], False)),
}


# Changes each step must contain (a change set missing one is not the release change).
REQUIRED = {
    "SecurityFoundation": {"RuntimeBoundary"},
    "Application": {"DemoApiRoleDefaultPolicy5BF8A044"},
    "HostedRuntime:dormant": {"ApiTask"},
    "HostedRuntime:activate": {"ApiService"},
    "Processing": set(templates.DELTAS["Processing"]),
}
# Resources CloudFormation lists only because they reference an attribute of a resource
# that the same change set modifies in place ("Dynamic" evaluation; CloudFormation cannot
# know beforehand that the attribute stays the same). Each maps to the exact attributes it
# may depend on. Such an entry is set aside, not classified, only when every one of its
# details is such a reference and every referenced resource is itself modified with no
# replacement, so the attribute cannot change.
DYNAMIC_REFERENCES = {
    "Processing": {
        "UploadCleanupScheduleAllowEventRuleMarathonPhotoDevUploadCleanupDA273ECA6D61366F": {
            "UploadCleanup938E33F2.Arn",
            "UploadCleanupSchedule66CEE25C.Arn",
        },
    },
}
LIVE_PROCESSING = {
    "reservedConcurrency": {
        "marathon-photo-dev-worker": None,
        "marathon-photo-dev-upload-cleanup": None,
    },
    "mappingState": "Enabled",
    "mappingBatchSize": 1,
    "mappingMaximumConcurrency": templates.WORKER_MAX_CONCURRENCY,
    "cleanupRule": "ENABLED",
}


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def manifest() -> dict[str, Any]:
    result: dict[str, Any] = json.loads(MANIFEST_PATH.read_bytes())
    return result


def manifest_hash() -> str:
    return sha(templates.canonical(manifest()))


def load_record(path: Path) -> dict[str, str]:
    require(path.resolve().is_relative_to((ROOT / "infra/.tools").resolve()), "private_record_path")
    record = json.loads(path.read_bytes())
    require(set(record) == RECORD_FIELDS, "record_fields")
    require(re.fullmatch(r"P6-001-[A-Z0-9-]{8,100}", record["reference"]), "approval_reference")
    for key in ("imageDigest", "imageConfigDigest"):
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", record[key]), "record_digest")
    for key in ("sourceArchiveSha256", "frontendArchiveSha256", "frontendZipSha256"):
        require(re.fullmatch(r"[0-9a-f]{64}", record[key]), "record_hash")
    require(re.fullmatch(r"[0-9a-f]{64}\.zip", record["workerPackageKey"]), "record_worker_key")
    require(
        re.fullmatch(templates.FACE_THRESHOLD_PATTERN, record["faceMatchThreshold"])
        and record["faceMatchThreshold"] != "",
        "record_face_threshold",
    )
    require(
        re.fullmatch(
            templates.SANDBOX_PARAMETER["AllowedPattern"], record["sandboxRecipientAddress"]
        ),
        "record_sandbox_recipient",
    )
    return dict(record)


def aws() -> tuple[Any, Any]:
    import boto3
    from botocore.config import Config

    session = boto3.Session(region_name=REGION)
    config = Config(
        connect_timeout=5, read_timeout=20, retries={"max_attempts": 3, "mode": "standard"}
    )
    identity = session.client("sts", config=config).get_caller_identity()
    require(identity["Account"] == ACCOUNT, "account_binding")
    require(":user/" in identity["Arn"], "own_identity_required")
    return session, config


def step_parameters(step: str, record: dict[str, str]) -> dict[str, str]:
    if step in {"SecurityFoundation", "Application"}:
        return {"SandboxRecipientAddress": record["sandboxRecipientAddress"]}
    if step == "HostedRuntime:dormant":
        return {
            "Phase4ApiImageDigest": record["imageDigest"],
            "Phase4PreviousApiTaskArn": templates.CURRENT_API_TASK,
            "Phase4ActivateApi": "false",
            "FaceProvider": "rekognition",
            "FaceMatchThreshold": record["faceMatchThreshold"],
            "PaymentTestMode": "true",
        }
    if step == "HostedRuntime:activate":
        return {"Phase4ActivateApi": "true"}
    return {"WorkerPackageKey": record["workerPackageKey"]}


def live_template(cf: Any, stack_id: str) -> str:
    body = cf.get_template(StackName=stack_id, TemplateStage="Original")["TemplateBody"]
    return sha(templates.canonical(json.loads(body) if isinstance(body, str) else body))


def processing_state(session: Any, config: Any) -> dict[str, Any]:
    """The live activation state the Processing release template records."""
    lam = session.client("lambda", config=config)
    events = session.client("events", config=config)
    state = {
        name: lam.get_function_concurrency(FunctionName=name).get("ReservedConcurrentExecutions")
        for name in ("marathon-photo-dev-worker", "marathon-photo-dev-upload-cleanup")
    }
    mappings = lam.list_event_source_mappings(FunctionName="marathon-photo-dev-worker")[
        "EventSourceMappings"
    ]
    require(len(mappings) == 1, "worker_mapping_count")
    mapping = mappings[0]
    return {
        "reservedConcurrency": state,
        "mappingState": mapping["State"],
        "mappingBatchSize": mapping["BatchSize"],
        "mappingMaximumConcurrency": mapping.get("ScalingConfig", {}).get("MaximumConcurrency"),
        "cleanupRule": events.describe_rule(Name="marathon-photo-dev-upload-cleanup")["State"],
    }


def preflight(session: Any, config: Any) -> dict[str, Any]:
    m = manifest()
    cf = session.client("cloudformation", config=config)
    result: dict[str, Any] = {"stacks": {}}
    for name, binding in m["stacks"].items():
        current = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        digest = live_template(cf, binding["id"])
        require(
            current["StackStatus"] in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}, "stack_not_stable"
        )
        require(current.get("RoleARN") == binding["roleArn"], "stack_execution_role_changed")
        require(digest in {binding["baseSha256"], binding["releaseSha256"]}, "stack_template_drift")
        result["stacks"][name] = "base" if digest == binding["baseSha256"] else "release"
    require(
        processing_state(session, config) == LIVE_PROCESSING,
        "processing_activation_state_changed",
    )
    # A CloudFormation update adds one managed-policy version; IAM keeps at most five.
    iam = session.client("iam", config=config)
    boundary = f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/RuntimeBoundary"
    versions = iam.list_policy_versions(PolicyArn=boundary)["Versions"]
    if result["stacks"]["SecurityFoundation"] == "base":
        require(len(versions) <= 4, "runtime_boundary_version_limit")
    result["runtimeBoundaryVersions"] = len(versions)
    result["processingActivationMatchesRelease"] = True
    ecs = session.client("ecs", config=config)
    service = ecs.describe_services(cluster=m["api"]["cluster"], services=[m["api"]["service"]])[
        "services"
    ][0]
    result["apiService"] = {
        "onRunningRevision4": service["taskDefinition"] == templates.CURRENT_API_TASK,
        "desired": service["desiredCount"],
        "running": service["runningCount"],
    }
    rds = session.client("rds", config=config)
    db = rds.describe_db_instances(DBInstanceIdentifier=INSTANCE)["DBInstances"][0]
    result["database"] = {
        "available": db["DBInstanceStatus"] == "available",
        "deletionProtection": db["DeletionProtection"],
        "pitrMinutes": int((time.time() - db["LatestRestorableTime"].timestamp()) // 60),
    }
    return result


def classify(changes: dict[str, tuple[str, str]], step: str) -> dict[str, list[str]]:
    """Every change must be an expected Modify with the expected replacement, and every
    required change must be present."""
    _, expected = STEPS[step]
    unexpected = sorted(
        k
        for k, (action, replacement) in changes.items()
        if k not in expected
        or action != "Modify"
        or (replacement != "False" and not expected[k])
        or (expected[k] and replacement != "True")
    )
    missing = sorted(REQUIRED[step] - set(changes))
    return {"unexpected": unexpected, "missing": missing}


def set_aside_dynamic_references(
    changes: dict[str, tuple[str, str]], details: dict[str, list], step: str
) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Remove the DYNAMIC_REFERENCES entries that are only references to an unchanged
    attribute; everything else stays for classify."""
    kept, aside = dict(changes), []
    for key, causes in DYNAMIC_REFERENCES.get(step, {}).items():
        if key not in changes:
            continue
        action, replacement = changes[key]
        entries = details.get(key) or []
        only_references = bool(entries) and all(
            d.get("Evaluation") == "Dynamic"
            and d.get("ChangeSource") == "ResourceAttribute"
            and d.get("CausingEntity") in causes
            and (d.get("Target") or {}).get("Attribute") == "Properties"
            for d in entries
        )
        stable = all(
            changes.get(cause.split(".", 1)[0], ("", ""))[1] == "False"
            and changes[cause.split(".", 1)[0]][0] == "Modify"
            for cause in {d.get("CausingEntity") for d in entries}
            if isinstance(cause, str)
        )
        if (
            action == "Modify"
            and replacement in {"Conditional", "False"}
            and only_references
            and stable
        ):
            del kept[key]
            aside.append(key)
    return kept, sorted(aside)


def change_set_changes(
    cf: Any, stack_id: str, change_id: str
) -> tuple[dict[str, Any], dict, dict[str, list]]:
    pages, token = [], None
    while True:
        kwargs = {"StackName": stack_id, "ChangeSetName": change_id}
        if token:
            kwargs["NextToken"] = token
        page = cf.describe_change_set(**kwargs)
        pages.append(page)
        token = page.get("NextToken")
        if not token:
            break
    changes, details = {}, {}
    for page in pages:
        for item in page.get("Changes", []):
            rc = item["ResourceChange"]
            changes[rc["LogicalResourceId"]] = (rc["Action"], rc.get("Replacement", "False"))
            details[rc["LogicalResourceId"]] = rc.get("Details") or []
    return pages[0], changes, details


def credential_seconds() -> float:
    """Seconds left on the exported credentials (aws configure export-credentials)."""
    from datetime import datetime

    value = os.environ.get("AWS_CREDENTIAL_EXPIRATION")
    require(value, "export_credentials_with_expiration_required")
    expires = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return expires.timestamp() - time.time()


def require_fresh_credentials(minimum: int = 600) -> None:
    require(credential_seconds() >= minimum, "refresh_credentials_before_this_step")


def changeset(session: Any, config: Any, step: str, record: dict[str, str]) -> dict[str, Any]:
    name, _ = STEPS[step]
    binding = manifest()["stacks"][name]
    cf = session.client("cloudformation", config=config)
    current = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
    require(current["StackStatus"] in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}, "stack_not_stable")
    require(current.get("RoleARN") == binding["roleArn"], "stack_execution_role_changed")
    digest = live_template(cf, binding["id"])
    allowed = (
        {binding["releaseSha256"]}
        if step == "HostedRuntime:activate"
        else {binding["baseSha256"], binding["releaseSha256"]}
    )
    require(digest in allowed, "stack_template_drift")
    if step == "Processing":
        require(processing_state(session, config) == LIVE_PROCESSING, "processing_state")
    body = templates.output_path(name).read_bytes()
    require(sha(body) == binding["releaseSha256"], "release_template_binding")
    template = json.loads(body)
    updates = step_parameters(step, record)
    old = {p["ParameterKey"] for p in current["Parameters"]}
    parameters = []
    for key, definition in template["Parameters"].items():
        if key in updates:
            parameters.append({"ParameterKey": key, "ParameterValue": updates[key]})
        elif key in old:
            parameters.append({"ParameterKey": key, "UsePreviousValue": True})
        else:
            require("Default" in definition, "new_parameter_value_required")
    change_name = "p6-release-" + step.lower().replace(":", "-") + "-" + secrets.token_hex(4)
    request: dict[str, Any] = {
        "StackName": binding["id"],
        "ChangeSetName": change_name,
        "ChangeSetType": "UPDATE",
        "TemplateBody": body.decode(),
        "Parameters": parameters,
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
        "Description": record["reference"],
    }
    if binding["roleArn"]:
        request["RoleARN"] = binding["roleArn"]
    created = cf.create_change_set(**request)
    deadline = time.monotonic() + 180
    while True:
        change, changes, details = change_set_changes(cf, binding["id"], created["Id"])
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    require(change["Status"] == "CREATE_COMPLETE", "change_set_failed_inspect_in_console")
    summary = {k: {"action": a, "replacement": r} for k, (a, r) in sorted(changes.items())}
    changes, aside = set_aside_dynamic_references(changes, details, step)
    verdict = classify(changes, step)
    clean = not verdict["unexpected"] and not verdict["missing"]
    shown = {
        p["ParameterKey"]: p.get("ParameterValue")
        for p in change.get("Parameters", [])
        if not template["Parameters"][p["ParameterKey"]].get("NoEcho")
    }
    return {
        "step": step,
        "changeSetName": change_name,
        "parameters": shown,
        "changes": summary,
        "dynamicReferencesSetAside": aside,
        **verdict,
        "nextIfReviewed": f"execute {step} {change_name}" if clean else None,
    }


def wait_for_stack(cf: Any, binding: dict[str, Any], step: str) -> dict[str, Any]:
    """Wait while credentials last; CloudFormation continues if they run out."""
    while True:
        status = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["StackStatus"]
        if not status.endswith("_IN_PROGRESS"):
            break
        if credential_seconds() < 60:
            raise ValueError("still_in_progress_refresh_credentials_then_run_wait")
        time.sleep(10)
    require(status == "UPDATE_COMPLETE", "stack_update_failed_inspect_without_retry")
    require(
        live_template(cf, binding["id"]) == binding["releaseSha256"], "release_template_readback"
    )
    if step.startswith("HostedRuntime:"):
        stack = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        values = {p["ParameterKey"]: p.get("ParameterValue") for p in stack["Parameters"]}
        expected = "true" if step == "HostedRuntime:activate" else "false"
        require(values.get("Phase4ActivateApi") == expected, "activation_parameter_readback")
    return {"step": step, "status": status}


def execute(
    session: Any, config: Any, step: str, change_name: str, record: dict[str, str]
) -> dict[str, Any]:
    name, _ = STEPS[step]
    require(
        re.fullmatch(
            r"p6-release-" + re.escape(step.lower().replace(":", "-")) + "-[0-9a-f]{8}", change_name
        ),
        "change_set_name_binding",
    )
    require_fresh_credentials()
    binding = manifest()["stacks"][name]
    cf = session.client("cloudformation", config=config)
    change, changes, details = change_set_changes(cf, binding["id"], change_name)
    require(
        change["Status"] == "CREATE_COMPLETE" and change["ExecutionStatus"] == "AVAILABLE",
        "change_set_not_executable",
    )
    # Recheck everything changeset reported: the exact release template, its parameter
    # set and only the expected changes.
    changes, _ = set_aside_dynamic_references(changes, details, step)
    verdict = classify(changes, step)
    require(not verdict["unexpected"] and not verdict["missing"], "change_set_not_as_expected")
    body = cf.get_template(StackName=binding["id"], ChangeSetName=change_name)["TemplateBody"]
    document = json.loads(body) if isinstance(body, str) else body
    require(sha(templates.canonical(document)) == binding["releaseSha256"], "change_set_template")
    release = json.loads(templates.output_path(name).read_bytes())
    require(
        {p["ParameterKey"] for p in change.get("Parameters", [])} == set(release["Parameters"]),
        "change_set_parameters",
    )
    # Values too: the step's own values, every other one unchanged. NoEcho values read
    # back as '****' and cannot be compared.
    updates = step_parameters(step, record)
    stack = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
    previous = {p["ParameterKey"]: p.get("ParameterValue") for p in stack["Parameters"]}
    for parameter in change["Parameters"]:
        key, value = parameter["ParameterKey"], parameter.get("ParameterValue")
        if release["Parameters"][key].get("NoEcho"):
            continue
        expected = updates.get(key, previous.get(key, release["Parameters"][key].get("Default")))
        require(value == str(expected), "change_set_parameter_value")
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=change_name)
    return wait_for_stack(cf, binding, step)


def wait(session: Any, config: Any, step: str) -> dict[str, Any]:
    name, _ = STEPS[step]
    cf = session.client("cloudformation", config=config)
    return wait_for_stack(cf, manifest()["stacks"][name], step)


# --- private migration task (adapted from phase4_launch) ---------------------------------


def seal(value: dict[str, Any], password: str) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    salt, nonce = secrets.token_bytes(32), secrets.token_bytes(12)
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=AAD).derive(password.encode())
    return base64.b64encode(
        salt + nonce + AESGCM(key).encrypt(nonce, zlib.compress(templates.canonical(value), 9), AAD)
    ).decode()


class WithoutDocstrings(ast.NodeTransformer):
    def visit_Expr(self, node: ast.Expr) -> ast.AST | None:
        return (
            None
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
            else node
        )


OPERATOR_SOURCES = ("release_migration", "release_private_task")


def operator_source_hashes() -> dict[str, str]:
    return {name: sha((HERE / (name + ".py")).read_bytes()) for name in OPERATOR_SOURCES}


def command(digest: str) -> list[str]:
    # Ship only the reviewed operator files, pinned in the committed manifest.
    require(
        operator_source_hashes() == manifest()["privateTasks"]["operatorSourcesSha256"],
        "operator_source_binding",
    )
    sources = {
        name: ast.unparse(WithoutDocstrings().visit(ast.parse((HERE / (name + ".py")).read_text())))
        for name in OPERATOR_SOURCES
    }
    packed = base64.b85encode(lzma.compress(templates.canonical(sources), preset=9)).decode()
    loader = (
        "import base64,lzma,json,types,sys,logging;logging.disable(logging.CRITICAL);"
        "s=json.loads(lzma.decompress(base64.b85decode("
        + repr(packed)
        + ")));\nfor n,v in s.items():\n m=types.ModuleType(n);m.__file__='/app/'+n+'.py';"
        "sys.modules[n]=m;exec(compile(v,m.__file__,'exec'),m.__dict__)\n"
        "sys.modules['release_private_task'].main(" + repr(digest) + ")"
    )
    return ["/app/.venv/bin/python", "-c", loader]


def overrides(digest: str, sealed: str) -> dict[str, Any]:
    result = {
        "taskRoleArn": INITIALIZER,
        "containerOverrides": [
            {
                "name": "api",
                "command": command(digest),
                "environment": [{"name": "MARATHON_MIGRATION_SEALED", "value": sealed}],
            }
        ],
    }
    require(len(templates.canonical(result)) <= 8192, "ecs_override_size")
    return result


def latest_backup(rds: Any) -> str:
    db = rds.describe_db_instances(DBInstanceIdentifier=INSTANCE)["DBInstances"][0]
    require(
        db["DBInstanceStatus"] == "available"
        and db["DbiResourceId"] == "db-PGGQDMOTSYEX3J4E4QDKCEC3AA"
        and db["DeletionProtection"] is True
        and db["BackupRetentionPeriod"] >= 1
        and db["PubliclyAccessible"] is False
        and db["StorageEncrypted"] is True
        and 0 <= time.time() - db["LatestRestorableTime"].timestamp() < 900,
        "backup_database_preflight",
    )
    snapshots = rds.describe_db_snapshots(DBInstanceIdentifier=INSTANCE, SnapshotType="automated")[
        "DBSnapshots"
    ]
    eligible = [
        s
        for s in snapshots
        if s["Status"] == "available"
        and s["Encrypted"] is True
        and s["KmsKeyId"] == db["KmsKeyId"]
        and 0 <= time.time() - s["SnapshotCreateTime"].timestamp() < 86400
    ]
    require(eligible, "usable_automated_backup_required")
    return str(max(eligible, key=lambda s: s["SnapshotCreateTime"])["DBSnapshotArn"])


def migrate(session: Any, config: Any, record: dict[str, str]) -> dict[str, Any]:
    # A fresh 15-minute login leaves time for the bounded run; check before starting.
    require_fresh_credentials(780)
    m = manifest()
    digest = manifest_hash()
    private = m["privateTasks"]
    cf = session.client("cloudformation", config=config)
    runtime = m["stacks"]["HostedRuntime"]
    require(live_template(cf, runtime["id"]) == runtime["releaseSha256"], "dormant_step_required")
    stack = cf.describe_stacks(StackName=runtime["id"])["Stacks"][0]
    values = {p["ParameterKey"]: p.get("ParameterValue") for p in stack["Parameters"]}
    require(
        values["Phase4ActivateApi"] == "false"
        and values["Phase4ApiImageDigest"] == record["imageDigest"],
        "dormant_parameters",
    )
    task_definition = cf.describe_stack_resource(
        StackName=runtime["id"], LogicalResourceId="ApiTask"
    )["StackResourceDetail"]["PhysicalResourceId"]
    ecs = session.client("ecs", config=config)
    task = ecs.describe_task_definition(taskDefinition=task_definition)["taskDefinition"]
    uri = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{REPOSITORY}@{record['imageDigest']}"
    require(
        task["family"] == m["api"]["family"]
        and task["revision"] > 4
        and len(task["containerDefinitions"]) == 1
        and task["containerDefinitions"][0]["name"] == "api"
        and task["containerDefinitions"][0]["image"] == uri
        and task["runtimePlatform"]["cpuArchitecture"] == "ARM64",
        "operator_task_binding",
    )
    service = ecs.describe_services(cluster=private["clusterArn"], services=[m["api"]["service"]])[
        "services"
    ][0]
    require(
        service["networkConfiguration"] == private["networkConfiguration"]
        and service["taskDefinition"] == templates.CURRENT_API_TASK
        and service["desiredCount"] == 1
        and service["runningCount"] == 1,
        "service_must_stay_on_revision_4",
    )
    backup = latest_backup(session.client("rds", config=config))
    sqs = session.client("sqs", config=config)
    attrs = sqs.get_queue_attributes(
        QueueUrl=private["processingQueueUrl"],
        AttributeNames=[
            "ApproximateNumberOfMessages",
            "ApproximateNumberOfMessagesNotVisible",
            "ApproximateNumberOfMessagesDelayed",
        ],
    )["Attributes"]
    require(
        len(attrs) == 3 and all(int(v) == 0 for v in attrs.values()),
        "processing_window_not_quiescent",
    )
    bootstrap = json.loads(
        session.client("secretsmanager", config=config).get_secret_value(
            SecretId=private["bootstrapSecretArn"]
        )["SecretString"]
    )
    require(
        bootstrap["username"] == "marathon_bootstrap" and len(bootstrap["password"]) >= 16,
        "bootstrap_secret_binding",
    )
    request = {
        "manifest": digest,
        "approval": record["reference"],
        "mode": "migrate",
        "task": task_definition,
        "notBefore": int(time.time()) - 10,
        "expires": int(time.time()) + 900,
        "nonce": secrets.token_hex(16),
        "inventory": private["releaseInventorySha256"],
        "core": private["reviewedCoreSha256"],
        "backup": backup,
        "quiescentAt": int(time.time()),
        "image": record["imageDigest"],
        "imageConfig": record["imageConfigDigest"],
    }
    started = ecs.run_task(
        cluster=private["clusterArn"],
        taskDefinition=task_definition,
        count=1,
        launchType="FARGATE",
        platformVersion="1.4.0",
        enableExecuteCommand=False,
        networkConfiguration=private["networkConfiguration"],
        overrides=overrides(digest, seal(request, bootstrap["password"])),
        clientToken=request["nonce"],
        startedBy="P6Release" + request["nonce"][:16],
    )
    require(not started.get("failures") and len(started.get("tasks", [])) == 1, "task_start")
    arn = started["tasks"][0]["taskArn"]
    print(json.dumps({"privateTaskStarted": arn.rsplit("/", 1)[1]}))
    return migration_result(session, config, arn.rsplit("/", 1)[1], started_at=time.time())


def migration_result(
    session: Any, config: Any, task_id: str, *, started_at: float | None = None
) -> dict[str, Any]:
    """Wait for the private task and read its one result line. Stops the task only when
    its own bounded run time has passed; never because local credentials ran out."""
    private = manifest()["privateTasks"]
    require(re.fullmatch(r"[0-9a-f]{32}", task_id), "task_id")
    ecs = session.client("ecs", config=config)
    cluster = private["clusterArn"]
    arn = cluster.replace(":cluster/", ":task/") + "/" + task_id
    while True:
        found = ecs.describe_tasks(cluster=cluster, tasks=[arn])
        require(
            len(found.get("tasks", [])) == 1 and not found.get("failures"),
            "task_not_found_inspect_logs",
        )
        current = found["tasks"][0]
        require(str(current.get("startedBy", "")).startswith("P6Release"), "not_a_release_task")
        if current["lastStatus"] == "STOPPED":
            result = task_result(session.client("logs", config=config), arn)
            require(
                current["containers"][0].get("exitCode") == 0
                and result.get("releasePrivateCompleted") is True
                and all(v is True for v in result.values()),
                "private_task_failed_inspect_without_retry:" + json.dumps(result),
            )
            return {"migrated": True, "evidence": result}
        begun = current.get("createdAt")
        age = time.time() - (begun.timestamp() if begun else (started_at or time.time()))
        if age > private["maximumSecondsPerRun"] + 60:
            ecs.stop_task(cluster=cluster, task=arn, reason="P6-001 release deadline")
            raise ValueError("private_task_deadline_stopped_inspect_without_retry")
        if credential_seconds() < 60:
            raise ValueError("task_still_running_refresh_credentials_then_run_migrate_result")
        time.sleep(5)


def task_result(logs: Any, arn: str) -> dict[str, Any]:
    """The task prints one sanitized JSON line; allow bounded log delivery lag."""
    stream = "runtime/api/" + arn.rsplit("/", 1)[1]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            events = logs.get_log_events(
                logGroupName="MarathonPhotoDev-HostedRuntime-v1",
                logStreamName=stream,
                startFromHead=True,
            )["events"]
        except logs.exceptions.ResourceNotFoundException:
            events = []
        found = []
        for event in events:
            try:
                value = json.loads(event["message"])
            except (ValueError, TypeError):
                continue
            if isinstance(value, dict) and "releasePrivateCompleted" in value:
                found.append(value)
        require(len(found) <= 1, "private_task_readback_ambiguous")
        if found:
            return found[0]
        time.sleep(3)
    raise ValueError("private_task_readback_failed_inspect_without_retry")


# --- artifact publication -----------------------------------------------------------------


def publish_api(
    session: Any, config: Any, artifacts: Path, record: dict[str, str]
) -> dict[str, Any]:
    import tarfile

    import release_artifacts
    from phase4_publish import verified_available

    sealed = release_artifacts.seal_api(
        artifacts / "api.oci.tar", artifacts / "application-source.tar"
    )
    require(
        sealed["imageManifestDigest"] == record["imageDigest"]
        and sealed["imageConfigDigest"] == record["imageConfigDigest"]
        and sealed["sourceArchiveSha256"] == record["sourceArchiveSha256"],
        "api_artifact_binding",
    )
    image = record["imageDigest"]
    ecr = session.client("ecr", config=config)
    repository = ecr.describe_repositories(registryId=ACCOUNT, repositoryNames=[REPOSITORY])[
        "repositories"
    ][0]
    require(repository["imageTagMutability"] == "IMMUTABLE", "repository_binding")
    found = ecr.batch_get_image(
        registryId=ACCOUNT,
        repositoryName=REPOSITORY,
        imageIds=[{"imageTag": TAG}],
        acceptedMediaTypes=["application/vnd.oci.image.manifest.v1+json"],
    )
    if found["images"]:
        require(found["images"][0]["imageId"]["imageDigest"] == image, "existing_tag_conflict")
        return {"apiPublished": True, "existingIdenticalImageReused": True}
    with tarfile.open(artifacts / "api.oci.tar") as handle:
        index = json.load(handle.extractfile("index.json"))  # type: ignore[arg-type]
        manifest_bytes = handle.extractfile(  # type: ignore[union-attr]
            "blobs/sha256/" + index["manifests"][0]["digest"][7:]
        ).read()
        require("sha256:" + sha(manifest_bytes) == image, "manifest_digest")
        image_manifest = json.loads(manifest_bytes)
        descriptors = [image_manifest["config"], *image_manifest["layers"]]
        available = ecr.batch_check_layer_availability(
            registryId=ACCOUNT,
            repositoryName=REPOSITORY,
            layerDigests=[d["digest"] for d in descriptors],
        )
        present = verified_available(available, descriptors)
        for descriptor in descriptors:
            if descriptor["digest"] in present:
                continue
            upload = ecr.initiate_layer_upload(registryId=ACCOUNT, repositoryName=REPOSITORY)
            size = upload["partSize"]
            stream = handle.extractfile("blobs/sha256/" + descriptor["digest"][7:])
            offset, digest = 0, hashlib.sha256()
            while part := stream.read(size):  # type: ignore[union-attr]
                ack = ecr.upload_layer_part(
                    registryId=ACCOUNT,
                    repositoryName=REPOSITORY,
                    uploadId=upload["uploadId"],
                    partFirstByte=offset,
                    partLastByte=offset + len(part) - 1,
                    layerPartBlob=part,
                )
                require(ack["lastByteReceived"] == offset + len(part) - 1, "registry_upload_ack")
                digest.update(part)
                offset += len(part)
            require(
                offset == descriptor["size"]
                and "sha256:" + digest.hexdigest() == descriptor["digest"],
                "registry_blob",
            )
            done = ecr.complete_layer_upload(
                registryId=ACCOUNT,
                repositoryName=REPOSITORY,
                uploadId=upload["uploadId"],
                layerDigests=[descriptor["digest"]],
            )
            require(done["layerDigest"] == descriptor["digest"], "registry_blob_digest")
        put = ecr.put_image(
            registryId=ACCOUNT,
            repositoryName=REPOSITORY,
            imageTag=TAG,
            imageDigest=image,
            imageManifest=manifest_bytes.decode(),
            imageManifestMediaType=image_manifest["mediaType"],
        )
        require(put["image"]["imageId"]["imageDigest"] == image, "registry_manifest_digest")
    return {"apiPublished": True}


def publish_worker(
    session: Any, config: Any, artifacts: Path, record: dict[str, str]
) -> dict[str, Any]:
    import release_artifacts
    from botocore.exceptions import ClientError

    sealed = release_artifacts.seal_worker(artifacts / "worker.zip")
    require(sealed["packageKey"] == record["workerPackageKey"], "worker_artifact_binding")
    body = (artifacts / "worker.zip").read_bytes()
    s3 = session.client("s3", config=config)
    checksum = base64.b64encode(hashlib.sha256(body).digest()).decode()
    try:
        head = s3.head_object(
            Bucket=ASSETS,
            Key=record["workerPackageKey"],
            ExpectedBucketOwner=ACCOUNT,
            ChecksumMode="ENABLED",
        )
        require(
            head["ContentLength"] == len(body) and head.get("ChecksumSHA256") == checksum,
            "existing_worker_package_differs",
        )
        return {"workerPublished": True, "existingIdenticalPackageReused": True}
    except ClientError as error:
        require(error.response["Error"]["Code"] in {"404", "NoSuchKey", "NotFound"}, "worker_head")
    s3.put_object(
        Bucket=ASSETS,
        Key=record["workerPackageKey"],
        Body=body,
        ChecksumSHA256=checksum,
        IfNoneMatch="*",
        ExpectedBucketOwner=ACCOUNT,
    )
    return {"workerPublished": True}


def publish_frontend(session: Any, artifacts: Path, record: dict[str, str]) -> dict[str, Any]:
    from phase4_publish import publish_frontend as publish

    result: dict[str, Any] = publish(
        session,
        artifacts / "frontend-build.tar",
        record["frontendArchiveSha256"],
        record["frontendZipSha256"],
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("preflight")
    for name in ("publish-api", "publish-worker", "publish-frontend"):
        sub.add_parser(name).add_argument("--artifacts", type=Path, required=True)
    sub.add_parser("changeset").add_argument("step", choices=sorted(STEPS))
    run = sub.add_parser("execute")
    run.add_argument("step", choices=sorted(STEPS))
    run.add_argument("name")
    sub.add_parser("wait").add_argument("step", choices=sorted(STEPS))
    sub.add_parser("migrate")
    sub.add_parser("migrate-result").add_argument("task_id")
    args = parser.parse_args()
    record = load_record(args.record)
    if args.action not in {"preflight", "changeset", "wait", "migrate-result"}:
        require_fresh_credentials(300 if args.action.startswith("publish") else 600)
    session, config = aws()
    if args.action == "preflight":
        result = preflight(session, config)
    elif args.action == "publish-api":
        result = publish_api(session, config, args.artifacts, record)
    elif args.action == "publish-worker":
        result = publish_worker(session, config, args.artifacts, record)
    elif args.action == "publish-frontend":
        result = publish_frontend(session, args.artifacts, record)
    elif args.action == "changeset":
        result = changeset(session, config, args.step, record)
    elif args.action == "execute":
        result = execute(session, config, args.step, args.name, record)
    elif args.action == "wait":
        result = wait(session, config, args.step)
    elif args.action == "migrate-result":
        result = migration_result(session, config, args.task_id)
    else:
        result = migrate(session, config, record)
    print(json.dumps(result, indent=1, sort_keys=True, default=str))


def safe_main() -> None:
    """Print only a fixed label or AWS error code; never request values or messages."""
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:
        from phase4_contract import OperationFailure

        if isinstance(error, OperationFailure):
            # Sanitized by construction (reviewed operation labels and error-code allowlist);
            # checked again so nothing else can reach the output.
            report = error.report()
            shown: dict[str, Any] = {"completed": False, "label": "operation_failed"}
            for key, pattern in (
                ("operation", r"[a-z0-9_.-]{1,80}"),
                ("errorCode", r"[A-Za-z0-9]{1,80}"),
                ("guard", r"[a-z0-9_]{1,100}"),
            ):
                value = report.get(key)
                if isinstance(value, str) and re.fullmatch(pattern, value):
                    shown[key] = value
            print(json.dumps(shown))
            raise SystemExit(1) from None
        response = getattr(error, "response", None)
        code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
        text = str(error)
        label = (
            text
            if isinstance(error, ValueError)
            and re.fullmatch(r"[a-z0-9_]+(:\{.*\})?", text, re.DOTALL)
            else type(error).__name__
        )
        print(json.dumps({"completed": False, "label": label, "awsErrorCode": code}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    safe_main()
