"""P6-002 part 2, attended: move the live HostedRuntime stack from the P5-007 release template to
the P6-002 one (pipeline_templates.py: Phase4PreviousApiTaskArn accepts any API revision).

Run once with your own identity (marathon-dev profile, exported), under its own recorded
production_aws decision, before the first pipeline run after the part 2 merge:

    eval "$(aws configure export-credentials --profile marathon-dev --format env)"
    python deploy_template.py changeset P6-002-REFERENCE  # creates and checks; changes nothing
    python deploy_template.py execute NAME     # re-checks, executes, waits, reads back

The change set must have no resource changes, every parameter keeps its value, and the
template is exactly the committed release file. Output is fixed labels and hashes only.
Not yet seen on AWS: whether CloudFormation creates a change set whose only change is a
parameter constraint (no resources, no values). If it fails it instead ("didn't contain
changes"), the tool deletes it and stops with change_set_failed; nothing changed.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for tool in ("p6-001", "p5-007", "p5-010"):
    sys.path.insert(1, str(HERE.parent / tool))

import api_release as p5010  # noqa: E402
import pipeline_templates  # noqa: E402
from release_deploy import aws, change_set_changes  # noqa: E402

NAME = re.compile(r"p6-002-template-[0-9a-f]{8}")
OLD = HERE.parent / "p5-007" / "release" / "release.json"
NEW = HERE / "release" / "release.json"
REFERENCE = re.compile(r"P6-002-[A-Z0-9-]{8,100}")


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def bindings() -> tuple[dict[str, Any], str, str, dict[str, Any]]:
    require(not pipeline_templates.stale(), "release_templates_stale")
    old = json.loads(OLD.read_bytes())["stacks"]["HostedRuntime"]
    new = json.loads(NEW.read_bytes())["stacks"]["HostedRuntime"]
    require(new["baseSha256"] == old["releaseSha256"] and new["id"] == old["id"], "manifest")
    body = (HERE / "release" / "HostedRuntime.release.template.json").read_bytes()
    require(p5010.sha(body) == new["releaseSha256"], "template_file")
    return new, old["releaseSha256"], body.decode(), json.loads(body)["Parameters"]


def check(cf: Any, binding: dict[str, Any], name: str, parameters: dict[str, Any]) -> None:
    deadline = time.monotonic() + 180
    while True:
        change, changes, _ = change_set_changes(cf, binding["id"], name)
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    require(change["Status"] == "CREATE_COMPLETE", "change_set_failed")
    require(change["ExecutionStatus"] == "AVAILABLE", "change_set_not_executable")
    require(changes == {}, "change_set_has_resource_changes")
    require(change.get("RoleARN") == binding["roleArn"], "change_set_role")
    require(REFERENCE.fullmatch(change.get("Description") or ""), "change_set_reference")
    require(p5010.live_digest(cf, binding["id"], name) == binding["releaseSha256"], "template")
    live = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["Parameters"]
    previous = {p["ParameterKey"]: p.get("ParameterValue") for p in live}
    proposed = {p["ParameterKey"]: p.get("ParameterValue") for p in change["Parameters"]}
    require(set(proposed) == set(previous) == set(parameters), "parameter_keys")
    for key, value in proposed.items():
        if not parameters[key].get("NoEcho"):
            require(value == previous[key], "parameter_value")


def changeset(session: Any, config: Any, reference: str) -> dict[str, Any]:
    require(REFERENCE.fullmatch(reference), "approval_reference")
    binding, old_sha, body, parameters = bindings()
    cf = session.client("cloudformation", config=config)
    stack = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
    require(stack["StackStatus"] in {"UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}, "stack_state")
    require(p5010.live_digest(cf, binding["id"]) == old_sha, "live_template_not_p5_007")
    name = f"p6-002-template-{secrets.token_hex(4)}"
    cf.create_change_set(
        StackName=binding["id"],
        ChangeSetName=name,
        ChangeSetType="UPDATE",
        TemplateBody=body,
        Parameters=[{"ParameterKey": k, "UsePreviousValue": True} for k in parameters],
        Capabilities=["CAPABILITY_NAMED_IAM"],
        RoleARN=binding["roleArn"],
        Description=reference,
    )
    try:
        check(cf, binding, name, parameters)
    except BaseException:
        cf.delete_change_set(StackName=binding["id"], ChangeSetName=name)
        raise
    return {
        "changeSet": name,
        "reference": reference,
        "resourceChanges": 0,
        "templateSha256": binding["releaseSha256"],
    }


def execute(session: Any, config: Any, name: str) -> dict[str, Any]:
    require(NAME.fullmatch(name), "change_set_name")
    binding, old_sha, _, parameters = bindings()
    cf = session.client("cloudformation", config=config)
    require(p5010.live_digest(cf, binding["id"]) == old_sha, "live_template_not_p5_007")
    check(cf, binding, name, parameters)
    reference = cf.describe_change_set(StackName=binding["id"], ChangeSetName=name)["Description"]
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=name)
    deadline = time.monotonic() + 900
    while True:
        status = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]["StackStatus"]
        if not status.endswith("_IN_PROGRESS"):
            break
        require(time.monotonic() < deadline, "stack_update_still_running_check_console")
        time.sleep(10)
    require(status == "UPDATE_COMPLETE", "stack_update_failed")
    require(p5010.live_digest(cf, binding["id"]) == binding["releaseSha256"], "template_readback")
    return {"reference": reference, "updated": True, "templateSha256": binding["releaseSha256"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("changeset").add_argument("reference")
    sub.add_parser("execute").add_argument("name")
    args = parser.parse_args()
    session, config = aws()
    if args.action == "changeset":
        result = changeset(session, config, args.reference)
    else:
        result = execute(session, config, args.name)
    print(json.dumps(result, indent=1, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:
        text = str(error)
        response = getattr(error, "response", None)
        code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
        label = (
            text
            if isinstance(error, ValueError) and re.fullmatch(r"[a-z0-9_]+", text)
            else (
                "aws:" + code
                if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9]{1,80}", code)
                else type(error).__name__
            )
        )
        print(json.dumps({"completed": False, "label": label}))
        raise SystemExit(1) from None
