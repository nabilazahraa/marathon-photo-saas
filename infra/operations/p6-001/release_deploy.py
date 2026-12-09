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
    state = processing_state(session, config)
    require(
        state
        == {
            "reservedConcurrency": {
                "marathon-photo-dev-worker": None,
                "marathon-photo-dev-upload-cleanup": None,
            },
            "mappingState": "Enabled",
            "mappingBatchSize": 1,
            "mappingMaximumConcurrency": templates.WORKER_MAX_CONCURRENCY,
            "cleanupRule": "ENABLED",
        },
        "processing_activation_state_changed",
    )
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


def changeset(session: Any, config: Any, step: str, record: dict[str, str]) -> dict[str, Any]:
    name, expected = STEPS[step]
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
        require(processing_state(session, config)["mappingState"] == "Enabled", "processing_state")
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
        change = cf.describe_change_set(StackName=binding["id"], ChangeSetName=created["Id"])
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    require(change["Status"] == "CREATE_COMPLETE", "change_set_failed_inspect_in_console")
    changes = {}
    for item in change["Changes"]:
        rc = item["ResourceChange"]
        changes[rc["LogicalResourceId"]] = (rc["Action"], rc.get("Replacement", "False"))
    summary = {k: {"action": a, "replacement": r} for k, (a, r) in sorted(changes.items())}
    unexpected = [
        k
        for k, (action, replacement) in changes.items()
        if k not in expected
        or action != "Modify"
        or (replacement != "False" and not expected[k])
        or (expected[k] and replacement != "True")
    ]
    return {
        "step": step,
        "changeSetName": change_name,
        "changes": summary,
        "unexpected": unexpected,
        "nextIfReviewed": None if unexpected else f"execute {step} {change_name}",
    }


def execute(session: Any, config: Any, step: str, change_name: str) -> dict[str, Any]:
    name, _ = STEPS[step]
    require(
        re.fullmatch(
            r"p6-release-" + re.escape(step.lower().replace(":", "-")) + "-[0-9a-f]{8}", change_name
        ),
        "change_set_name_binding",
    )
    binding = manifest()["stacks"][name]
    cf = session.client("cloudformation", config=config)
    change = cf.describe_change_set(StackName=binding["id"], ChangeSetName=change_name)
    require(
        change["Status"] == "CREATE_COMPLETE" and change["ExecutionStatus"] == "AVAILABLE",
        "change_set_not_executable",
    )
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=change_name)
    deadline = time.monotonic() + 1800
    while True:
        status = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["StackStatus"]
        if not status.endswith("_IN_PROGRESS"):
            break
        require(time.monotonic() < deadline, "stack_update_deadline_inspect_in_console")
        time.sleep(10)
    require(status == "UPDATE_COMPLETE", "stack_update_failed_inspect_without_retry")
    require(
        live_template(cf, binding["id"]) == binding["releaseSha256"], "release_template_readback"
    )
    return {"step": step, "status": status}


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


def command(digest: str) -> list[str]:
    sources = {
        name: ast.unparse(WithoutDocstrings().visit(ast.parse((HERE / (name + ".py")).read_text())))
        for name in ("release_migration", "release_private_task")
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
    deadline = time.monotonic() + private["maximumSecondsPerRun"]
    try:
        while time.monotonic() < deadline:
            current = ecs.describe_tasks(cluster=private["clusterArn"], tasks=[arn])["tasks"][0]
            if current["lastStatus"] == "STOPPED":
                result = task_result(session.client("logs", config=config), arn)
                require(
                    current["containers"][0].get("exitCode") == 0
                    and result.get("releasePrivateCompleted") is True
                    and all(v is True for v in result.values()),
                    "private_task_failed_inspect_without_retry:" + json.dumps(result),
                )
                return {"migrated": True, "evidence": result}
            time.sleep(5)
        raise ValueError("private_task_deadline")
    finally:
        current = ecs.describe_tasks(cluster=private["clusterArn"], tasks=[arn])["tasks"][0]
        if current["lastStatus"] != "STOPPED":
            ecs.stop_task(cluster=private["clusterArn"], task=arn, reason="P6-001 release deadline")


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
        require(head["ContentLength"] == len(body), "existing_worker_package_size")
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
    sub.add_parser("migrate")
    args = parser.parse_args()
    record = load_record(args.record)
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
        result = execute(session, config, args.step, args.name)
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
        response = getattr(error, "response", None)
        code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
        label = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(json.dumps({"completed": False, "label": label, "awsErrorCode": code}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    safe_main()
