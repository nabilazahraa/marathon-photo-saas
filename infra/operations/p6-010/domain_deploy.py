"""P6-010 operator tool: the guarded AWS steps of the fotosho.co switch (runbook p6-010-domain.md).

    cd infra/operations/p6-010
    AWS_PROFILE=marathon-dev uv run --project ../../../apps/api python domain_deploy.py ACTION

ACTION:
- plan / apply: move HostedRuntime from the P6-009 template (manifest baseSha256) to the
  P6-010 one (release/). Run together with switching the Gen3 app's MARATHON_WEB_ORIGIN.
- rollback-plan / rollback: move HostedRuntime back to the P6-009 template.
- upload-origin-plan / upload-origin: set the Storage stack's UploadOrigin to
  https://fotosho.co, template unchanged.

Every move keeps every other parameter's value, requires the other release stacks on their
release templates, and may change only the listed resources: HostedRuntime ApiTask (replaced:
one environment value) and ApiService (moves to it; so Phase4ActivateApi must be true), or the
Storage originals bucket (CORS only, not replaced) and, when CloudFormation lists it, the
originals bucket policy (only as a dynamic re-evaluation of the bucket's Arn). A change set
that would do anything else is deleted before it runs; a plan deletes its change set too.
After a HostedRuntime move the template is read back and the API service must finish its
rollout on the new task definition.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import boto3

HERE = Path(__file__).resolve().parent
RELEASE = HERE / "release"
PREVIOUS = HERE.parent / "p6-009" / "release"
STACK = "HostedRuntime"
ACCOUNT = "089296488629"
REGION = "us-east-1"
PUBLIC_WEB_ORIGIN = "https://fotosho.co"
STORAGE_STACK = "MarathonPhotoDevStorage"
UPLOAD_ORIGIN = "UploadOrigin"
ALLOWED = {"ApiTask": ("Modify", "True"), "ApiService": ("Modify", "False")}
STORAGE_BUCKET = "Originals63BA965B"
STORAGE_POLICY = "OriginalsPolicyF3AD4964"
STORAGE_ALLOWED = {STORAGE_BUCKET: ("Modify", "False"), STORAGE_POLICY: ("Modify", "False")}
# CloudFormation may list the policy because it names the bucket's Arn (12 Dec 2026 it did).
STORAGE_OPTIONAL = frozenset({STORAGE_POLICY})
STABLE = {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}
STACK_WAIT = 1200
SERVICE_WAIT = 900
POLL = 15


class Refused(SystemExit):
    pass


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def require(value: object, label: str) -> None:
    if not value:
        raise Refused(f"refused: {label}")


def manifest() -> dict[str, Any]:
    result: dict[str, Any] = json.loads((RELEASE / "release.json").read_bytes())
    return result


def template(folder: Path = RELEASE) -> bytes:
    """A committed HostedRuntime template: P6-010 (releaseSha256) or P6-009 (baseSha256)."""
    raw = (folder / f"{STACK}.release.template.json").read_bytes()
    key = "releaseSha256" if folder == RELEASE else "baseSha256"
    require(sha(canonical(json.loads(raw))) == manifest()["stacks"][STACK][key], "template_file")
    return raw


def digest(cf: Any, stack_id: str, change_set: str | None = None) -> str:
    kwargs = (
        {"StackName": stack_id, "ChangeSetName": change_set}
        if change_set
        else {"StackName": stack_id, "TemplateStage": "Original"}
    )
    body = cf.get_template(**kwargs)["TemplateBody"]
    return sha(canonical(json.loads(body) if isinstance(body, str) else body))


def state(cf: Any) -> str:
    """HostedRuntime on 'base' (P6-009) or 'release' (P6-010); the others on their release."""
    result = "release"
    for name, binding in manifest()["stacks"].items():
        found = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        require(found["StackStatus"] in STABLE, "stack_not_stable:" + name.lower())
        live = digest(cf, binding["id"])
        if name == STACK and live == binding["baseSha256"] and live != binding["releaseSha256"]:
            result = "base"
        else:
            require(live == binding["releaseSha256"], "template:" + name.lower())
    return result


def parameters(cf: Any, stack: str) -> dict[str, Any]:
    found = cf.describe_stacks(StackName=stack)["Stacks"][0]
    return {p["ParameterKey"]: p.get("ParameterValue") for p in found.get("Parameters", [])}


def discard(cf: Any, stack: str, name: str) -> None:
    """Best effort: the refusal matters more than the cleanup; name what is left."""
    try:
        cf.delete_change_set(StackName=stack, ChangeSetName=name)
    except Exception:  # noqa: BLE001
        print(f"warning: delete change set {name} on {stack} by hand", file=sys.stderr)


def changes(cf: Any, stack: str, name: str) -> tuple[dict[str, Any], dict[str, tuple[str, str]]]:
    deadline = time.monotonic() + 180
    while True:
        change = cf.describe_change_set(StackName=stack, ChangeSetName=name)
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    # A paged list could hide a change behind an optional entry: refuse rather than page.
    require(not change.get("NextToken"), "change_set_paged")
    found = {
        c["ResourceChange"]["LogicalResourceId"]: (
            c["ResourceChange"]["Action"],
            str(c["ResourceChange"].get("Replacement")),
        )
        for c in change.get("Changes", [])
    }
    return change, found


def run_change_set(
    cf: Any,
    stack: str,
    request: dict[str, Any],
    allowed: dict[str, tuple[str, str]],
    expected: dict[str, Any],
    definitions: dict[str, Any],
    execute: bool,
    template_sha: str | None = None,
    optional: frozenset[str] = frozenset(),
    check: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Create, check, then delete (plan or refusal) or execute and wait for the stack."""
    name = f"p6-010-{secrets.token_hex(4)}"
    cf.create_change_set(StackName=stack, ChangeSetName=name, ChangeSetType="UPDATE", **request)
    try:
        change, found = changes(cf, stack, name)
        require(change["Status"] == "CREATE_COMPLETE", "change_set_failed")
        require(change["ExecutionStatus"] == "AVAILABLE", "change_set_not_executable")
        require(
            set(allowed) - optional <= set(found)
            and all(allowed.get(k) == v for k, v in found.items()),
            "change_set_not_as_expected",
        )
        if check:
            check(change)
        if template_sha:
            require(digest(cf, stack, name) == template_sha, "change_set_template")
        values = {p["ParameterKey"]: p.get("ParameterValue") for p in change.get("Parameters", [])}
        require(set(values) == set(definitions), "change_set_parameters")
        for key, value in values.items():
            if not definitions[key].get("NoEcho"):
                require(value == expected[key], "parameter_value:" + key)
    except BaseException:
        discard(cf, stack, name)
        raise
    if not execute:
        discard(cf, stack, name)
        return {"result": "plan_ok", "changes": sorted(found)}
    before = cf.describe_stacks(StackName=stack)["Stacks"][0].get("LastUpdatedTime")
    cf.execute_change_set(StackName=stack, ChangeSetName=name)
    deadline = time.monotonic() + STACK_WAIT
    while True:
        time.sleep(POLL)
        found_stack = cf.describe_stacks(StackName=stack)["Stacks"][0]
        status = found_stack["StackStatus"]
        moved = found_stack.get("LastUpdatedTime") != before
        if moved and (status in STABLE or status.endswith("FAILED")):
            break
        require(time.monotonic() < deadline, "stack_wait")
    require(status == "UPDATE_COMPLETE", "stack_status:" + status)
    return {"result": "applied", "stackStatus": status}


def wait_service(session: Any) -> str:
    """The API service finishes its rollout on the task definition the stack now names."""
    api = manifest()["api"]
    cf = session.client("cloudformation")
    task = cf.describe_stack_resource(
        StackName=manifest()["stacks"][STACK]["id"], LogicalResourceId="ApiTask"
    )["StackResourceDetail"]["PhysicalResourceId"]
    ecs = session.client("ecs")
    deadline = time.monotonic() + SERVICE_WAIT
    while True:
        service = ecs.describe_services(cluster=api["cluster"], services=[api["service"]])[
            "services"
        ][0]
        deployments = service.get("deployments", [])
        if (
            service.get("taskDefinition") == task
            and len(deployments) == 1
            and deployments[0].get("rolloutState") == "COMPLETED"
        ):
            return str(task)
        require(time.monotonic() < deadline, "service_rollout")
        time.sleep(POLL)


def move_runtime(session: Any, target: str, execute: bool) -> dict[str, Any]:
    """target 'release' applies P6-010; 'base' rolls back to P6-009."""
    cf = session.client("cloudformation")
    current = state(cf)
    if current == target:
        return {"result": "already_" + ("applied" if target == "release" else "rolled_back")}
    binding = manifest()["stacks"][STACK]
    body = template(RELEASE if target == "release" else PREVIOUS)
    previous = parameters(cf, binding["id"])
    definitions = json.loads(body)["Parameters"]
    require(set(previous) == set(definitions), "parameters")
    request = {
        "TemplateBody": body.decode(),
        "Parameters": [{"ParameterKey": k, "UsePreviousValue": True} for k in definitions],
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
        "Description": f"P6-010 fotosho.co allowed origin ({target})",
        "RoleARN": binding["roleArn"],
    }
    key = "releaseSha256" if target == "release" else "baseSha256"
    result = run_change_set(
        cf, binding["id"], request, ALLOWED, previous, definitions, execute, binding[key]
    )
    if execute:
        require(digest(cf, binding["id"]) == binding[key], "template_readback")
        result["apiTask"] = wait_service(session)
    return result


def storage_details(change: dict[str, Any]) -> None:
    """The bucket changes only its CORS; the policy only re-reads the bucket's Arn."""
    for entry in change.get("Changes", []):
        resource = entry["ResourceChange"]
        details = [
            (
                d.get("Evaluation"),
                d.get("ChangeSource"),
                d.get("CausingEntity"),
                d.get("Target", {}).get("Attribute"),
                d.get("Target", {}).get("Name"),
            )
            for d in resource.get("Details", [])
        ]
        if resource["LogicalResourceId"] == STORAGE_POLICY:
            arn = f"{STORAGE_BUCKET}.Arn"
            dynamic = ("Dynamic", "ResourceAttribute", arn, "Properties", "PolicyDocument")
            require(details == [dynamic], "policy_change_not_dynamic_arn")
        elif resource["LogicalResourceId"] == STORAGE_BUCKET:
            require(
                bool(details) and {d[3:] for d in details} == {("Properties", "CorsConfiguration")},
                "bucket_change_not_cors",
            )


def move_upload_origin(session: Any, execute: bool) -> dict[str, Any]:
    cf = session.client("cloudformation")
    previous = parameters(cf, STORAGE_STACK)
    if previous.get(UPLOAD_ORIGIN) == PUBLIC_WEB_ORIGIN:
        return {"result": "already_applied"}
    body = cf.get_template(StackName=STORAGE_STACK, TemplateStage="Original")["TemplateBody"]
    definitions = (json.loads(body) if isinstance(body, str) else body)["Parameters"]
    require(set(previous) == set(definitions) and UPLOAD_ORIGIN in definitions, "parameters")
    expected = {**previous, UPLOAD_ORIGIN: PUBLIC_WEB_ORIGIN}
    request = {
        "UsePreviousTemplate": True,
        "Parameters": [
            {"ParameterKey": k, "ParameterValue": PUBLIC_WEB_ORIGIN}
            if k == UPLOAD_ORIGIN
            else {"ParameterKey": k, "UsePreviousValue": True}
            for k in definitions
        ],
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
        "Description": "P6-010 fotosho.co upload origin",
    }
    return run_change_set(
        cf,
        STORAGE_STACK,
        request,
        STORAGE_ALLOWED,
        expected,
        definitions,
        execute,
        optional=STORAGE_OPTIONAL,
        check=storage_details,
    )


ACTIONS = {
    "plan": lambda s: move_runtime(s, "release", False),
    "apply": lambda s: move_runtime(s, "release", True),
    "rollback-plan": lambda s: move_runtime(s, "base", False),
    "rollback": lambda s: move_runtime(s, "base", True),
    "upload-origin-plan": lambda s: move_upload_origin(s, False),
    "upload-origin": lambda s: move_upload_origin(s, True),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=sorted(ACTIONS))
    args = parser.parse_args()
    session = boto3.Session(region_name=REGION)
    require(session.client("sts").get_caller_identity()["Account"] == ACCOUNT, "account")
    print(json.dumps(ACTIONS[args.action](session)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
