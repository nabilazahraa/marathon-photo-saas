"""Attended P5-010 release steps: a new API image on the hosted development stack.

P5-010 changes only API code (download links name the photo's type and file name). The
infrastructure stays exactly as P5-007 left it: every stack must still run its P5-007 release
template, and the HostedRuntime update reuses that live template (UsePreviousTemplate) and
changes one parameter, Phase4ApiImageDigest. CloudFormation registers a new API task
revision (the old one is kept) and moves the service to it.

Each step does one thing and stops on the first unexpected state; nothing retries. Run only
under the recorded production_aws decision for this release, with your own identity
(marathon-dev profile) exported into the environment:

    eval "$(aws configure export-credentials --profile marathon-dev --format env)"
    python api_release.py preflight
    python api_release.py --record ../../.tools/p5-010-record.json publish-api --artifacts DIR
    python api_release.py --record R changeset            then  execute NAME
    python api_release.py --record R wait                 (only if credentials ran out)

Rollback moves the API back to the image it ran before (the record's previousImageDigest):
the same changeset, execute and wait steps with --rollback.

The private record (never committed) holds the approval reference, the commit the image was
built from and the image digests. Links, keys and parameter secrets are never printed.

P4-009 (roster editing, 11 Dec 2026) is also an API-only change and is released with this
tool: the reference's task prefix names the release (P5-010 or P4-009), and the image tag and
change set names carry it. Its provenance checks are in docs/runbooks/p4-009-release.md.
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
sys.path.insert(1, str(HERE.parent / "p5-007"))

import api_artifacts  # noqa: E402
from download_templates import canonical  # noqa: E402  (P5-007: canonical template bytes)
from release_deploy import (  # noqa: E402  (P6-001 tool: generic, release-independent helpers)
    aws,
    change_set_changes,
    credential_seconds,
    require,
    require_fresh_credentials,
)

ROOT = HERE.parents[2]
# The infrastructure this release runs on: the P5-007 release, already deployed.
BASE_MANIFEST_PATH = HERE.parent / "p5-007" / "release" / "release.json"
ACCOUNT = "089296488629"
STACK = "HostedRuntime"
IMAGE_PARAMETER = "Phase4ApiImageDigest"
RECORD_FIELDS = {
    "reference",
    "sourceSha",
    "sourceArchiveSha256",
    "imageDigest",
    "imageConfigDigest",
    "previousImageDigest",
}
# A new API task revision (the old one is retained) and the service moves to it.
EXPECTED_CHANGES = {"ApiTask": ("Modify", "True"), "ApiService": ("Modify", "False")}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# API-only releases this tool may publish, each named by its approval reference's prefix.
RELEASES = ("P5-010", "P4-009")
REFERENCE = re.compile("(" + "|".join(map(re.escape, RELEASES)) + r")-[A-Z0-9-]{8,100}")


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def base_manifest() -> dict[str, Any]:
    result: dict[str, Any] = json.loads(BASE_MANIFEST_PATH.read_bytes())
    return result


def release(record: dict[str, str]) -> str:
    """The release the record approves, lower case (p5-010 or p4-009)."""
    match = REFERENCE.fullmatch(record["reference"])
    require(match, "approval_reference")
    return match.group(1).lower() if match else ""


def tag(record: dict[str, str]) -> str:
    return f"{release(record)}-api-" + record["sourceSha"][:7]


def load_record(path: Path) -> dict[str, str]:
    require(path.resolve().is_relative_to((ROOT / "infra/.tools").resolve()), "private_record_path")
    record = json.loads(path.read_bytes())
    require(isinstance(record, dict) and set(record) == RECORD_FIELDS, "record_fields")
    require(
        all(isinstance(value, str) for value in record.values()), "record_values_must_be_strings"
    )
    require(REFERENCE.fullmatch(record["reference"]), "approval_reference")
    require(re.fullmatch(r"[0-9a-f]{40}", record["sourceSha"]), "record_source_sha")
    require(re.fullmatch(r"[0-9a-f]{64}", record["sourceArchiveSha256"]), "record_source_archive")
    for key in ("imageDigest", "imageConfigDigest", "previousImageDigest"):
        require(DIGEST.fullmatch(record[key]), "record_digest")
    require(record["imageDigest"] != record["previousImageDigest"], "record_same_image")
    return dict(record)


def target_digest(record: dict[str, str], rollback: bool) -> str:
    return record["previousImageDigest"] if rollback else record["imageDigest"]


def source_digest(record: dict[str, str], rollback: bool) -> str:
    """The image the API must be on before this step."""
    return record["imageDigest"] if rollback else record["previousImageDigest"]


def live_digest(cf: Any, stack_id: str, change_set: str | None = None) -> str:
    kwargs = {"StackName": stack_id, "TemplateStage": "Original"}
    if change_set:
        kwargs = {"StackName": stack_id, "ChangeSetName": change_set}
    body = cf.get_template(**kwargs)["TemplateBody"]
    return sha(canonical(json.loads(body) if isinstance(body, str) else body))


def parameter_values(cf: Any) -> dict[str, Any]:
    stack = cf.describe_stacks(StackName=base_manifest()["stacks"][STACK]["id"])["Stacks"][0]
    return {p["ParameterKey"]: p.get("ParameterValue") for p in stack.get("Parameters", [])}


def release_parameters() -> dict[str, Any]:
    """Parameter definitions of the live HostedRuntime template (the P5-007 release)."""
    path = HERE.parent / "p5-007" / "release" / f"{STACK}.release.template.json"
    body = canonical(json.loads(path.read_bytes()))
    require(sha(body) == base_manifest()["stacks"][STACK]["releaseSha256"], "base_template_file")
    result: dict[str, Any] = json.loads(body)["Parameters"]
    return result


def require_base_infrastructure(cf: Any) -> None:
    """Every stack still runs its P5-007 release template; nothing else has moved."""
    for name, binding in base_manifest()["stacks"].items():
        stack = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        require(stack["StackStatus"] in {"UPDATE_COMPLETE", "CREATE_COMPLETE"}, "stack_not_stable")
        require(
            live_digest(cf, binding["id"]) == binding["releaseSha256"],
            "base_template_" + name.lower(),
        )


def api_service(session: Any, config: Any) -> dict[str, Any]:
    api = base_manifest()["api"]
    ecs = session.client("ecs", config=config)
    service = ecs.describe_services(cluster=api["cluster"], services=[api["service"]])["services"][
        0
    ]
    task = ecs.describe_task_definition(taskDefinition=service["taskDefinition"])["taskDefinition"]
    container = task["containerDefinitions"][0]
    deployments = service.get("deployments") or []
    return {
        "taskDefinition": service["taskDefinition"],
        "image": container["image"],
        "environmentNames": sorted(e["name"] for e in container.get("environment", [])),
        "desired": service["desiredCount"],
        "running": service["runningCount"],
        "deployments": len(deployments),
        "rollout": (deployments or [{}])[0].get("rolloutState"),
    }


def require_api_on(service: dict[str, Any], digest: str) -> None:
    require(service["image"].endswith("@" + digest), "api_image_not_as_expected")
    require(service["desired"] == service["running"] >= 1, "api_not_steady")
    require(service["deployments"] == 1 and service["rollout"] == "COMPLETED", "api_rolling_out")
    require("MARATHON_DOWNLOAD_ROLE_ARN" in service["environmentNames"], "download_environment")


def shown(service: dict[str, Any]) -> dict[str, Any]:
    return {
        "taskDefinition": service["taskDefinition"].rsplit("/", 1)[-1],
        "desired": service["desired"],
        "running": service["running"],
        "rollout": service["rollout"],
    }


def preflight(session: Any, config: Any) -> dict[str, Any]:
    """Read-only: the base infrastructure, the API's current image (the rollback target)."""
    cf = session.client("cloudformation", config=config)
    require_base_infrastructure(cf)
    parameters = parameter_values(cf)
    require(parameters.get("Phase4ActivateApi") == "true", "api_not_active")
    current = parameters.get(IMAGE_PARAMETER)
    require(isinstance(current, str) and DIGEST.fullmatch(current), "current_image_parameter")
    service = api_service(session, config)
    require_api_on(service, str(current))
    return {
        "baseInfrastructure": "P5-007 release templates on all stacks",
        "currentImageDigest": current,
        "apiService": shown(service),
    }


def image_in_registry(session: Any, config: Any, digest: str) -> bool:
    ecr = session.client("ecr", config=config)
    found = ecr.batch_get_image(
        registryId=ACCOUNT,
        repositoryName=base_manifest()["api"]["repository"],
        imageIds=[{"imageDigest": digest}],
        acceptedMediaTypes=["application/vnd.oci.image.manifest.v1+json"],
    )
    return bool(found["images"]) and found["images"][0]["imageId"]["imageDigest"] == digest


def tag_published(session: Any, config: Any, record: dict[str, str]) -> bool:
    ecr = session.client("ecr", config=config)
    found = ecr.batch_get_image(
        registryId=ACCOUNT,
        repositoryName=base_manifest()["api"]["repository"],
        imageIds=[{"imageTag": tag(record)}],
        acceptedMediaTypes=["application/vnd.oci.image.manifest.v1+json"],
    )
    if not found["images"]:
        return False
    require(found["images"][0]["imageId"]["imageDigest"] == record["imageDigest"], "tag_conflict")
    return True


def require_ready(
    session: Any, config: Any, record: dict[str, str], rollback: bool
) -> dict[str, Any]:
    cf = session.client("cloudformation", config=config)
    require_base_infrastructure(cf)
    parameters = parameter_values(cf)
    require(parameters.get("Phase4ActivateApi") == "true", "api_not_active")
    require(parameters.get(IMAGE_PARAMETER) == source_digest(record, rollback), "api_not_on_source")
    require_api_on(api_service(session, config), source_digest(record, rollback))
    if rollback:
        require(image_in_registry(session, config, record["previousImageDigest"]), "rollback_image")
    else:
        require(tag_published(session, config, record), "publish_api_first")
    return parameters


def changeset(session: Any, config: Any, record: dict[str, str], rollback: bool) -> dict[str, Any]:
    previous = require_ready(session, config, record, rollback)
    binding = base_manifest()["stacks"][STACK]
    cf = session.client("cloudformation", config=config)
    definitions = release_parameters()
    require(set(previous) == set(definitions), "live_parameters")
    parameters: list[dict[str, Any]] = [
        {"ParameterKey": key, "ParameterValue": target_digest(record, rollback)}
        if key == IMAGE_PARAMETER
        else {"ParameterKey": key, "UsePreviousValue": True}
        for key in definitions
    ]
    change_name = f"{release(record)}-{'rollback' if rollback else 'api'}-{secrets.token_hex(4)}"
    request: dict[str, Any] = {
        "StackName": binding["id"],
        "ChangeSetName": change_name,
        "ChangeSetType": "UPDATE",
        "UsePreviousTemplate": True,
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
    verdict = classify(changes)
    clean = not verdict["unexpected"] and not verdict["missing"]
    flag = " --rollback" if rollback else ""
    return {
        "step": "rollback" if rollback else "release",
        "changeSetName": change_name,
        "imageDigest": target_digest(record, rollback),
        "changes": {k: {"action": a, "replacement": r} for k, (a, r) in sorted(changes.items())},
        **verdict,
        "nextIfReviewed": f"execute{flag} {change_name}" if clean else None,
    }


def classify(changes: dict[str, tuple[str, str]]) -> dict[str, list[str]]:
    """Every change must be an expected entry, and every expected entry must be present."""
    unexpected = sorted(k for k, value in changes.items() if EXPECTED_CHANGES.get(k) != value)
    missing = sorted(set(EXPECTED_CHANGES) - set(changes))
    return {"unexpected": unexpected, "missing": missing}


def execute(
    session: Any, config: Any, change_name: str, record: dict[str, str], rollback: bool
) -> dict[str, Any]:
    kind = "rollback" if rollback else "api"
    require(
        re.fullmatch(f"{release(record)}-{kind}-[0-9a-f]{{8}}", change_name),
        "change_set_name_binding",
    )
    require_fresh_credentials()
    previous = require_ready(session, config, record, rollback)
    binding = base_manifest()["stacks"][STACK]
    cf = session.client("cloudformation", config=config)
    change, changes, _ = change_set_changes(cf, binding["id"], change_name)
    require(
        change["Status"] == "CREATE_COMPLETE" and change["ExecutionStatus"] == "AVAILABLE",
        "change_set_not_executable",
    )
    # Recheck everything changeset reported: the unchanged live template, the parameter set
    # and values (only the image differs), and only the expected changes.
    verdict = classify(changes)
    require(not verdict["unexpected"] and not verdict["missing"], "change_set_not_as_expected")
    require(change.get("Description") == record["reference"], "change_set_reference")
    require(
        live_digest(cf, binding["id"], change_name) == binding["releaseSha256"],
        "change_set_template",
    )
    definitions = release_parameters()
    require(
        {p["ParameterKey"] for p in change.get("Parameters", [])} == set(definitions),
        "change_set_parameters",
    )
    for parameter in change["Parameters"]:
        key, value = parameter["ParameterKey"], parameter.get("ParameterValue")
        if key == IMAGE_PARAMETER:
            require(value == target_digest(record, rollback), "change_set_image")
        elif not definitions[key].get("NoEcho"):  # NoEcho values read back as '****'.
            require(value == previous.get(key), "change_set_parameter_value")
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=change_name)
    return wait_for_stack(session, config, record, rollback)


def wait_for_stack(
    session: Any, config: Any, record: dict[str, str], rollback: bool
) -> dict[str, Any]:
    """Wait while credentials last; CloudFormation continues if they run out."""
    binding = base_manifest()["stacks"][STACK]
    cf = session.client("cloudformation", config=config)
    while True:
        status = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["StackStatus"]
        if not status.endswith("_IN_PROGRESS"):
            break
        if credential_seconds() < 60:
            raise ValueError("still_in_progress_refresh_credentials_then_run_wait")
        time.sleep(10)
    require(status == "UPDATE_COMPLETE", "stack_update_failed_inspect_without_retry")
    require(live_digest(cf, binding["id"]) == binding["releaseSha256"], "template_readback")
    parameters = parameter_values(cf)
    require(parameters.get("Phase4ActivateApi") == "true", "activation_readback")
    require(parameters.get(IMAGE_PARAMETER) == target_digest(record, rollback), "image_readback")
    service = api_service(session, config)
    require_api_on(service, target_digest(record, rollback))
    return {
        "step": "rollback" if rollback else "release",
        "status": status,
        "imageDigest": target_digest(record, rollback),
        "apiService": shown(service),
    }


def publish_api(
    session: Any, config: Any, artifacts: Path, record: dict[str, str]
) -> dict[str, Any]:
    """Upload the sealed image bytes under this release's immutable tag (the P5-007 publish
    steps, bound to this release's commit and record)."""
    sealed = api_artifacts.verify(artifacts, record["sourceSha"])
    require(
        sealed["imageManifestDigest"] == record["imageDigest"]
        and sealed["imageConfigDigest"] == record["imageConfigDigest"]
        and sealed["sourceArchiveSha256"] == record["sourceArchiveSha256"],
        "api_artifact_binding",
    )
    require_immutable_repository(session, config)
    if tag_published(session, config, record):
        return {"apiPublished": True, "existingIdenticalImageReused": True}
    upload_image(session, config, artifacts, record["imageDigest"], tag(record))
    return {"apiPublished": True, "tag": tag(record)}


def require_immutable_repository(session: Any, config: Any) -> None:
    ecr = session.client("ecr", config=config)
    repository = ecr.describe_repositories(
        registryId=ACCOUNT, repositoryNames=[base_manifest()["api"]["repository"]]
    )["repositories"][0]
    require(repository["imageTagMutability"] == "IMMUTABLE", "repository_binding")


def upload_image(session: Any, config: Any, artifacts: Path, image: str, tag_name: str) -> None:
    """Upload the sealed OCI blobs that the registry lacks, then the manifest under an
    immutable tag. Shared with the P6-002 deploy pipeline (infra/operations/p6-002)."""
    import tarfile

    from phase4_publish import verified_available

    repository_name = base_manifest()["api"]["repository"]
    ecr = session.client("ecr", config=config)
    require_immutable_repository(session, config)
    with tarfile.open(artifacts / api_artifacts.ARCHIVE) as handle:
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
            imageTag=tag_name,
            imageDigest=image,
            imageManifest=manifest_bytes.decode(),
            imageManifestMediaType=image_manifest["mediaType"],
        )
        require(put["image"]["imageId"]["imageDigest"] == image, "registry_manifest_digest")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("preflight")
    sub.add_parser("publish-api").add_argument("--artifacts", type=Path, required=True)
    sub.add_parser("changeset").add_argument("--rollback", action="store_true")
    run = sub.add_parser("execute")
    run.add_argument("--rollback", action="store_true")
    run.add_argument("name")
    sub.add_parser("wait").add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    record = None if args.action == "preflight" else load_record(_required(args.record))
    if args.action == "publish-api":
        require_fresh_credentials(300)
    session, config = aws()
    if args.action == "preflight":
        result = preflight(session, config)
    elif record is None:
        raise ValueError("record_required")
    elif args.action == "publish-api":
        result = publish_api(session, config, args.artifacts, record)
    elif args.action == "changeset":
        result = changeset(session, config, record, args.rollback)
    elif args.action == "execute":
        result = execute(session, config, args.name, record, args.rollback)
    else:
        result = wait_for_stack(session, config, record, args.rollback)
    print(json.dumps(result, indent=1, sort_keys=True, default=str))


def _required(path: Path | None) -> Path:
    require(path is not None, "record_required")
    return path  # type: ignore[return-value]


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
