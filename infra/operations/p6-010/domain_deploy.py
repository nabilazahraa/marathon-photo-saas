"""P6-010 operator step: apply the fotosho.co HostedRuntime template (release/), nothing else.

Run once, when https://fotosho.co serves the website, together with switching the Gen3 app's
MARATHON_WEB_ORIGIN (docs/runbooks/p6-010-domain.md). Every parameter keeps its value, the
other stacks must already run their release templates, and the change set may touch only the
API task (replaced: one environment value) and the API service (moves to it). A change set
that would do anything else is deleted before it runs.

    uv run --project apps/api python infra/operations/p6-010/domain_deploy.py plan
    uv run --project apps/api python infra/operations/p6-010/domain_deploy.py apply
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import time
from pathlib import Path
from typing import Any

import boto3

HERE = Path(__file__).resolve().parent
RELEASE = HERE / "release"
STACK = "HostedRuntime"
ACCOUNT = "089296488629"
REGION = "us-east-1"
ALLOWED = {"ApiTask": ("Modify", "True"), "ApiService": ("Modify", "False")}
STABLE = {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}
STACK_WAIT = 1200


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def require(value: object, label: str) -> None:
    if not value:
        raise SystemExit(f"refused: {label}")


def manifest() -> dict[str, Any]:
    result: dict[str, Any] = json.loads((RELEASE / "release.json").read_bytes())
    return result


def template() -> bytes:
    raw = (RELEASE / f"{STACK}.release.template.json").read_bytes()
    require(
        sha(canonical(json.loads(raw))) == manifest()["stacks"][STACK]["releaseSha256"],
        "template_file",
    )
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
    """'base' (P6-009 template, ready to apply) or 'release' (already applied)."""
    result = "release"
    for name, binding in manifest()["stacks"].items():
        found = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        require(found["StackStatus"] in STABLE, "stack_not_stable:" + name)
        live = digest(cf, binding["id"])
        if name == STACK and live == binding["baseSha256"] and live != binding["releaseSha256"]:
            result = "base"
        else:
            require(live == binding["releaseSha256"], "template:" + name.lower())
    return result


def changes(cf: Any, stack_id: str, name: str) -> tuple[dict[str, Any], dict[str, tuple[str, str]]]:
    deadline = time.monotonic() + 180
    while True:
        change = cf.describe_change_set(StackName=stack_id, ChangeSetName=name)
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    found = {
        c["ResourceChange"]["LogicalResourceId"]: (
            c["ResourceChange"]["Action"],
            str(c["ResourceChange"].get("Replacement")),
        )
        for c in change.get("Changes", [])
    }
    return change, found


def apply(cf: Any, execute: bool) -> dict[str, Any]:
    if state(cf) == "release":
        return {"result": "already_applied"}
    binding = manifest()["stacks"][STACK]
    stack = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
    previous = {p["ParameterKey"]: p.get("ParameterValue") for p in stack.get("Parameters", [])}
    definitions = json.loads(template())["Parameters"]
    require(set(previous) == set(definitions), "parameters")
    name = f"p6-010-domain-{secrets.token_hex(4)}"
    cf.create_change_set(
        StackName=binding["id"],
        ChangeSetName=name,
        ChangeSetType="UPDATE",
        TemplateBody=template().decode(),
        Parameters=[{"ParameterKey": k, "UsePreviousValue": True} for k in definitions],
        Capabilities=["CAPABILITY_NAMED_IAM"],
        Description="P6-010 fotosho.co allowed origin",
        RoleARN=binding["roleArn"],
    )
    try:
        change, found = changes(cf, binding["id"], name)
        require(change["Status"] == "CREATE_COMPLETE", "change_set_failed")
        require(change["ExecutionStatus"] == "AVAILABLE", "change_set_not_executable")
        require(found == ALLOWED, "change_set_not_as_expected")
        require(digest(cf, binding["id"], name) == binding["releaseSha256"], "change_set_template")
        for parameter in change["Parameters"]:
            if not definitions[parameter["ParameterKey"]].get("NoEcho"):
                require(
                    parameter.get("ParameterValue") == previous[parameter["ParameterKey"]],
                    "parameter_value",
                )
    except BaseException:
        cf.delete_change_set(StackName=binding["id"], ChangeSetName=name)
        raise
    if not execute:
        cf.delete_change_set(StackName=binding["id"], ChangeSetName=name)
        return {"result": "plan_ok", "changes": sorted(found)}
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=name)
    deadline = time.monotonic() + STACK_WAIT
    while True:
        status = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["StackStatus"]
        if status in STABLE or status.endswith("FAILED"):
            break
        require(time.monotonic() < deadline, "stack_wait")
        time.sleep(15)
    require(status == "UPDATE_COMPLETE", "stack_status:" + status)
    require(digest(cf, binding["id"]) == binding["releaseSha256"], "template_readback")
    return {"result": "applied", "stackStatus": status}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "apply"])
    args = parser.parse_args()
    session = boto3.Session(region_name=REGION)
    identity = session.client("sts").get_caller_identity()
    require(identity["Account"] == ACCOUNT, "account")
    print(json.dumps(apply(session.client("cloudformation"), args.action == "apply")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
