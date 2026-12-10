"""Attended P5-007 release steps: the download role on the hosted development stack.

Each step does one thing and stops on the first unexpected state; nothing retries. Run only
under the recorded production_aws decision for this release, with your own identity
(marathon-dev profile) exported into the environment:

    eval "$(aws configure export-credentials --profile marathon-dev --format env)"
    python download_deploy.py --record ../../.tools/p5-007-record.json preflight

Steps, in order (docs/runbooks/p5-007-download-role.md):
    preflight
    publish-api --artifacts DIR
    changeset STEP, then execute STEP NAME   (STEP: SecurityFoundation, Application,
                                              HostedRuntime, in this order)
    wait STEP                                 (only if credentials ran out while waiting)

The private record (never committed) holds the approval reference and the sealed image
digests. Every existing stack parameter keeps its previous value (the NoEcho sender and
sandbox recipient included); only the HostedRuntime image and rollback revision change.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "p6-001"))

import download_templates as templates  # noqa: E402
from release_deploy import (  # noqa: E402  (P6-001 tool: generic, release-independent helpers)
    aws,
    change_set_changes,
    credential_seconds,
    require,
    require_fresh_credentials,
)

ROOT = HERE.parents[2]
MANIFEST_PATH = HERE / "release" / "release.json"
ACCOUNT = "089296488629"
REGION = "us-east-1"
RECORD_FIELDS = {"reference", "imageDigest", "imageConfigDigest", "sourceArchiveSha256"}
DOWNLOAD_ROLE = "MarathonPhotoDev-Download"
RUNTIME_BOUNDARY = f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/RuntimeBoundary"
# IAM managed policies: at most 6,144 characters, whitespace excluded, after substitution.
MANAGED_POLICY_LIMIT = 6144
# Expected change set entries per step: (action, replacement).
STEPS: dict[str, dict[str, tuple[str, str]]] = {
    "SecurityFoundation": {
        "RuntimeBoundary": ("Modify", "False"),
        "DownloadRole": ("Add", "False"),
    },
    "Application": {"DemoApiRoleDefaultPolicy5BF8A044": ("Modify", "False")},
    # A new API revision (the old one is retained) and the service moves to it.
    "HostedRuntime": {"ApiTask": ("Modify", "True"), "ApiService": ("Modify", "False")},
}
ORDER = list(STEPS)


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def manifest() -> dict[str, Any]:
    result: dict[str, Any] = json.loads(MANIFEST_PATH.read_bytes())
    return result


def tag() -> str:
    return "p5-007-download-" + manifest()["source"]["commit"][:7]


def release_template(name: str) -> tuple[bytes, dict[str, Any]]:
    """The committed release template, bound to the manifest (canonical bytes)."""
    document = json.loads(templates.output_path(name).read_bytes())
    body = templates.canonical(document)
    require(sha(body) == manifest()["stacks"][name]["releaseSha256"], "release_template_binding")
    return body, document


def load_record(path: Path) -> dict[str, str]:
    require(path.resolve().is_relative_to((ROOT / "infra/.tools").resolve()), "private_record_path")
    record = json.loads(path.read_bytes())
    require(isinstance(record, dict) and set(record) == RECORD_FIELDS, "record_fields")
    require(re.fullmatch(r"P5-007-[A-Z0-9-]{8,100}", record["reference"]), "approval_reference")
    for key in ("imageDigest", "imageConfigDigest"):
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", record[key]), "record_digest")
    require(
        record["sourceArchiveSha256"] == manifest()["source"]["sourceArchiveSha256"],
        "record_source_archive",
    )
    return dict(record)


def step_parameters(step: str, record: dict[str, str]) -> dict[str, str]:
    """Values this release sets; every other parameter keeps its previous value."""
    if step == "HostedRuntime":
        return {
            "Phase4ApiImageDigest": record["imageDigest"],
            "Phase4PreviousApiTaskArn": templates.CURRENT_API_TASK,
            "Phase4ActivateApi": "true",
        }
    return {}


def live_digest(cf: Any, stack_id: str) -> str:
    body = cf.get_template(StackName=stack_id, TemplateStage="Original")["TemplateBody"]
    return sha(templates.canonical(json.loads(body) if isinstance(body, str) else body))


def stack_states(cf: Any) -> dict[str, str]:
    """Each stack is on its base (P6-001) or release (P5-007) template, in release order."""
    states = {}
    for name in ORDER:
        binding = manifest()["stacks"][name]
        current = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        require(
            current["StackStatus"] in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}, "stack_not_stable"
        )
        require(current.get("RoleARN") == binding["roleArn"], "stack_execution_role_changed")
        digest = live_digest(cf, binding["id"])
        require(digest in {binding["baseSha256"], binding["releaseSha256"]}, "stack_template_drift")
        states[name] = "base" if digest == binding["baseSha256"] else "release"
    flags = [states[name] == "release" for name in ORDER]
    require(flags == sorted(flags, reverse=True), "release_order")
    return states


def parameter_values(cf: Any, name: str) -> dict[str, Any]:
    stack = cf.describe_stacks(StackName=manifest()["stacks"][name]["id"])["Stacks"][0]
    return {p["ParameterKey"]: p.get("ParameterValue") for p in stack["Parameters"]}


def boundary_characters(document: dict[str, Any]) -> int:
    return len(re.sub(r"\s", "", json.dumps(document, separators=(",", ":"))))


def boundary_growth() -> int:
    """Characters the release adds to the resolved RuntimeBoundary document."""
    arn = f"arn:aws:iam::{ACCOUNT}:role/marathon-photo/dev/{DOWNLOAD_ROLE}"
    return len(json.dumps(arn)) + 1 + len(templates.ASSUMPTION_SID) - len("OnlyUploadAssumption")


def role_exists(iam: Any) -> bool:
    try:
        role = iam.get_role(RoleName=DOWNLOAD_ROLE)["Role"]
    except Exception as error:  # botocore ClientError; boto3 is imported lazily by aws()
        code = getattr(error, "response", {}).get("Error", {}).get("Code")
        require(code == "NoSuchEntity", "download_role_read")
        return False
    require(role["Path"] == templates.ROLE_PATH, "download_role_path")
    require(
        role.get("PermissionsBoundary", {}).get("PermissionsBoundaryArn") == RUNTIME_BOUNDARY,
        "download_role_boundary",
    )
    return True


def preflight(session: Any, config: Any) -> dict[str, Any]:
    m = manifest()
    cf = session.client("cloudformation", config=config)
    iam = session.client("iam", config=config)
    states = stack_states(cf)
    result: dict[str, Any] = {"stacks": states}
    # RuntimeBoundary: one more version on update (IAM keeps at most five) and the quota.
    versions = iam.list_policy_versions(PolicyArn=RUNTIME_BOUNDARY)["Versions"]
    default = next(v for v in versions if v["IsDefaultVersion"])
    document = iam.get_policy_version(PolicyArn=RUNTIME_BOUNDARY, VersionId=default["VersionId"])[
        "PolicyVersion"
    ]["Document"]
    if isinstance(document, str):
        from urllib.parse import unquote

        document = json.loads(unquote(document))
    size = boundary_characters(document)
    assumption = [s for s in document["Statement"] if "sts:AssumeRole" in json.dumps(s)]
    require(len(assumption) == 1, "runtime_boundary_assumption")
    if states["SecurityFoundation"] == "base":
        require(len(versions) <= 4, "runtime_boundary_version_limit")
        require(assumption[0].get("Sid") == "OnlyUploadAssumption", "runtime_boundary_base")
        require(size + boundary_growth() <= MANAGED_POLICY_LIMIT, "runtime_boundary_quota")
        require(not role_exists(iam), "download_role_already_exists")
    else:
        require(assumption[0].get("Sid") == templates.ASSUMPTION_SID, "runtime_boundary_release")
        require(role_exists(iam), "download_role_missing")
    result["runtimeBoundary"] = {
        "versions": len(versions),
        "defaultVersion": default["VersionId"],
        "characters": size,
        "charactersAfterRelease": size
        + (boundary_growth() if states["SecurityFoundation"] == "base" else 0),
        "limit": MANAGED_POLICY_LIMIT,
    }
    runtime = parameter_values(cf, "HostedRuntime")
    require(runtime.get("Phase4ActivateApi") == "true", "api_not_active")
    ecs = session.client("ecs", config=config)
    service = ecs.describe_services(cluster=m["api"]["cluster"], services=[m["api"]["service"]])[
        "services"
    ][0]
    if states["HostedRuntime"] == "base":
        require(service["taskDefinition"] == m["api"]["currentTaskDefinition"], "api_revision")
    result["apiService"] = {
        "taskDefinition": service["taskDefinition"].rsplit("/", 1)[-1],
        "desired": service["desiredCount"],
        "running": service["runningCount"],
        "rollout": (service.get("deployments") or [{}])[0].get("rolloutState"),
    }
    require(service["desiredCount"] == service["runningCount"] >= 1, "api_not_steady")
    return result


def image_published(session: Any, config: Any, record: dict[str, str]) -> bool:
    ecr = session.client("ecr", config=config)
    found = ecr.batch_get_image(
        registryId=ACCOUNT,
        repositoryName=manifest()["api"]["repository"],
        imageIds=[{"imageTag": tag()}],
        acceptedMediaTypes=["application/vnd.oci.image.manifest.v1+json"],
    )
    if not found["images"]:
        return False
    require(found["images"][0]["imageId"]["imageDigest"] == record["imageDigest"], "tag_conflict")
    return True


def classify(changes: dict[str, tuple[str, str]], step: str) -> dict[str, list[str]]:
    """Every change must be an expected entry, and every expected entry must be present."""
    expected = STEPS[step]
    unexpected = sorted(k for k, value in changes.items() if expected.get(k) != value)
    missing = sorted(set(expected) - set(changes))
    return {"unexpected": unexpected, "missing": missing}


def require_step_ready(session: Any, config: Any, step: str, record: dict[str, str]) -> None:
    cf = session.client("cloudformation", config=config)
    states = stack_states(cf)
    position = ORDER.index(step)
    require(states[step] == "base", "step_already_released")
    require(all(states[name] == "release" for name in ORDER[:position]), "earlier_step_first")
    if step == "HostedRuntime":
        require(image_published(session, config, record), "publish_api_first")
        require(parameter_values(cf, step).get("Phase4ActivateApi") == "true", "api_not_active")


def changeset(session: Any, config: Any, step: str, record: dict[str, str]) -> dict[str, Any]:
    require_step_ready(session, config, step, record)
    binding = manifest()["stacks"][step]
    cf = session.client("cloudformation", config=config)
    body, template = release_template(step)
    updates = step_parameters(step, record)
    old = set(parameter_values(cf, step))
    parameters = []
    for key, definition in template["Parameters"].items():
        if key in updates:
            parameters.append({"ParameterKey": key, "ParameterValue": updates[key]})
        elif key in old:
            parameters.append({"ParameterKey": key, "UsePreviousValue": True})
        else:
            require("Default" in definition, "new_parameter_value_required")
    change_name = "p5-007-" + step.lower() + "-" + secrets.token_hex(4)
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
        change, changes, _ = change_set_changes(cf, binding["id"], created["Id"])
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    require(change["Status"] == "CREATE_COMPLETE", "change_set_failed_inspect_in_console")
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
        "changes": {k: {"action": a, "replacement": r} for k, (a, r) in sorted(changes.items())},
        **verdict,
        "nextIfReviewed": f"execute {step} {change_name}" if clean else None,
    }


def wait_for_stack(session: Any, config: Any, step: str, record: dict[str, str]) -> dict[str, Any]:
    """Wait while credentials last; CloudFormation continues if they run out."""
    binding = manifest()["stacks"][step]
    cf = session.client("cloudformation", config=config)
    while True:
        status = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["StackStatus"]
        if not status.endswith("_IN_PROGRESS"):
            break
        if credential_seconds() < 60:
            raise ValueError("still_in_progress_refresh_credentials_then_run_wait")
        time.sleep(10)
    require(status == "UPDATE_COMPLETE", "stack_update_failed_inspect_without_retry")
    require(live_digest(cf, binding["id"]) == binding["releaseSha256"], "release_template_readback")
    result: dict[str, Any] = {"step": step, "status": status}
    if step == "SecurityFoundation":
        require(role_exists(session.client("iam", config=config)), "download_role_readback")
    if step == "HostedRuntime":
        require(
            parameter_values(cf, step).get("Phase4ActivateApi") == "true", "activation_readback"
        )
        m = manifest()
        ecs = session.client("ecs", config=config)
        service = ecs.describe_services(
            cluster=m["api"]["cluster"], services=[m["api"]["service"]]
        )["services"][0]
        require(
            service["taskDefinition"] != m["api"]["currentTaskDefinition"], "api_revision_readback"
        )
        task = ecs.describe_task_definition(taskDefinition=service["taskDefinition"])[
            "taskDefinition"
        ]
        container = task["containerDefinitions"][0]
        names = {e["name"] for e in container.get("environment", [])}
        require("MARATHON_DOWNLOAD_ROLE_ARN" in names, "download_environment_readback")
        require(container["image"].endswith("@" + record["imageDigest"]), "api_image_readback")
        result["apiService"] = {
            "taskDefinition": service["taskDefinition"].rsplit("/", 1)[-1],
            "desired": service["desiredCount"],
            "running": service["runningCount"],
        }
    return result


def execute(
    session: Any, config: Any, step: str, change_name: str, record: dict[str, str]
) -> dict[str, Any]:
    require(
        re.fullmatch(r"p5-007-" + re.escape(step.lower()) + "-[0-9a-f]{8}", change_name),
        "change_set_name_binding",
    )
    require_fresh_credentials()
    require_step_ready(session, config, step, record)
    binding = manifest()["stacks"][step]
    cf = session.client("cloudformation", config=config)
    change, changes, _ = change_set_changes(cf, binding["id"], change_name)
    require(
        change["Status"] == "CREATE_COMPLETE" and change["ExecutionStatus"] == "AVAILABLE",
        "change_set_not_executable",
    )
    # Recheck everything changeset reported: the exact release template, its parameter set
    # and values, and only the expected changes.
    verdict = classify(changes, step)
    require(not verdict["unexpected"] and not verdict["missing"], "change_set_not_as_expected")
    require(change.get("Description") == record["reference"], "change_set_reference")
    body = cf.get_template(StackName=binding["id"], ChangeSetName=change_name)["TemplateBody"]
    document = json.loads(body) if isinstance(body, str) else body
    require(sha(templates.canonical(document)) == binding["releaseSha256"], "change_set_template")
    _, release = release_template(step)
    require(
        {p["ParameterKey"] for p in change.get("Parameters", [])} == set(release["Parameters"]),
        "change_set_parameters",
    )
    # NoEcho values read back as '****' and cannot be compared.
    updates = step_parameters(step, record)
    previous = parameter_values(cf, step)
    for parameter in change["Parameters"]:
        key, value = parameter["ParameterKey"], parameter.get("ParameterValue")
        if release["Parameters"][key].get("NoEcho"):
            continue
        expected = updates.get(key, previous.get(key, release["Parameters"][key].get("Default")))
        require(value == str(expected), "change_set_parameter_value")
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=change_name)
    return wait_for_stack(session, config, step, record)


def publish_api(
    session: Any, config: Any, artifacts: Path, record: dict[str, str]
) -> dict[str, Any]:
    """Upload the sealed image bytes under this release's immutable tag (same checks as the
    P6-001 publish step)."""
    import tarfile

    import download_artifacts
    from phase4_publish import verified_available

    sealed = download_artifacts.seal_api(
        artifacts / "api.oci.tar", artifacts / "application-source.tar"
    )
    require(
        sealed["imageManifestDigest"] == record["imageDigest"]
        and sealed["imageConfigDigest"] == record["imageConfigDigest"]
        and sealed["sourceArchiveSha256"] == record["sourceArchiveSha256"],
        "api_artifact_binding",
    )
    image = record["imageDigest"]
    repository_name = manifest()["api"]["repository"]
    ecr = session.client("ecr", config=config)
    repository = ecr.describe_repositories(registryId=ACCOUNT, repositoryNames=[repository_name])[
        "repositories"
    ][0]
    require(repository["imageTagMutability"] == "IMMUTABLE", "repository_binding")
    if image_published(session, config, record):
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
            repositoryName=repository_name,
            layerDigests=[d["digest"] for d in descriptors],
        )
        present = verified_available(available, descriptors)
        for descriptor in descriptors:
            if descriptor["digest"] in present:
                continue
            upload = ecr.initiate_layer_upload(registryId=ACCOUNT, repositoryName=repository_name)
            size = upload["partSize"]
            stream = handle.extractfile("blobs/sha256/" + descriptor["digest"][7:])
            offset, digest = 0, hashlib.sha256()
            while part := stream.read(size):  # type: ignore[union-attr]
                ack = ecr.upload_layer_part(
                    registryId=ACCOUNT,
                    repositoryName=repository_name,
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
                repositoryName=repository_name,
                uploadId=upload["uploadId"],
                layerDigests=[descriptor["digest"]],
            )
            require(done["layerDigest"] == descriptor["digest"], "registry_blob_digest")
        put = ecr.put_image(
            registryId=ACCOUNT,
            repositoryName=repository_name,
            imageTag=tag(),
            imageDigest=image,
            imageManifest=manifest_bytes.decode(),
            imageManifestMediaType=image_manifest["mediaType"],
        )
        require(put["image"]["imageId"]["imageDigest"] == image, "registry_manifest_digest")
    return {"apiPublished": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("preflight")
    sub.add_parser("publish-api").add_argument("--artifacts", type=Path, required=True)
    sub.add_parser("changeset").add_argument("step", choices=ORDER)
    run = sub.add_parser("execute")
    run.add_argument("step", choices=ORDER)
    run.add_argument("name")
    sub.add_parser("wait").add_argument("step", choices=ORDER)
    args = parser.parse_args()
    record = load_record(args.record)
    if args.action == "publish-api":
        require_fresh_credentials(300)
    session, config = aws()
    if args.action == "preflight":
        result = preflight(session, config)
    elif args.action == "publish-api":
        result = publish_api(session, config, args.artifacts, record)
    elif args.action == "changeset":
        result = changeset(session, config, args.step, record)
    elif args.action == "execute":
        result = execute(session, config, args.step, args.name, record)
    else:
        result = wait_for_stack(session, config, args.step, record)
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
        text = str(error)
        label = (
            text
            if isinstance(error, ValueError) and re.fullmatch(r"[a-z0-9_]+", text)
            else type(error).__name__
        )
        shown_code = (
            code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9]{1,80}", code) else None
        )
        print(json.dumps({"completed": False, "label": label, "awsErrorCode": shown_code}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    safe_main()
