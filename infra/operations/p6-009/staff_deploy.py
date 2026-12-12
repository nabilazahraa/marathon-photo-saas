"""Attended P6-009 release steps: staff invitations on the hosted development stack.

Each step does one thing and stops on the first unexpected state; nothing retries. Run only
under the recorded production_aws decision for this release, with your own identity exported
into the environment:

    eval "$(aws configure export-credentials --profile marathon-dev --format env)"
    python staff_deploy.py --reference P6-009-YYYYMMDD-XXXX preflight

Steps, in order (docs/runbooks/p6-009-staff-invitations.md):
    preflight
    changeset STEP, then execute STEP NAME   (STEP: SecurityFoundation, then Application)
    wait STEP                                 (only if credentials ran out while waiting)

Applying the SecurityFoundation and Application templates also applies the undeployed P4-012
(PersonLabels) and P4-007 branding (BrandingObjects) deltas they build on, in the same
resources; a stack already on one of those releases is accepted as the starting point.

HostedRuntime is not a step here: the P6-002 pipeline sends its P6-009 template with the next
API image (deploy.py), once both earlier stacks run their P6-009 templates. Every stack
parameter keeps its previous value (the NoEcho sender and sandbox recipient included). No
image, secret or address is handled; output is fixed labels, names and counts only.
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

import staff_templates as templates  # noqa: E402
from release_deploy import (  # noqa: E402  (P6-001 tool: generic, release-independent helpers)
    aws,
    change_set_changes,
    credential_seconds,
    require,
    require_fresh_credentials,
)

MANIFEST_PATH = HERE / "release" / "release.json"
ACCOUNT = "089296488629"
RUNTIME_BOUNDARY = f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/RuntimeBoundary"
# IAM managed policies: at most 6,144 characters, whitespace excluded, after substitution.
MANAGED_POLICY_LIMIT = 6144
REFERENCE = re.compile(r"P6-009-[A-Z0-9-]{8,100}")
# Expected change set entries per step: (action, replacement).
STEPS: dict[str, dict[str, tuple[str, str]]] = {
    "SecurityFoundation": {"RuntimeBoundary": ("Modify", "False")},
    "Application": {"DemoApiRoleDefaultPolicy5BF8A044": ("Modify", "False")},
}
ORDER = list(STEPS)
STACKS = [*ORDER, "HostedRuntime"]
STABLE = {"CREATE_COMPLETE", "UPDATE_COMPLETE"}


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def manifest() -> dict[str, Any]:
    result: dict[str, Any] = json.loads(MANIFEST_PATH.read_bytes())
    return result


def release_template(name: str) -> tuple[bytes, dict[str, Any]]:
    """The committed release template, bound to the manifest (canonical bytes)."""
    document = json.loads((templates.OUT / f"{name}.release.template.json").read_bytes())
    body = templates.canonical(document)
    require(sha(body) == manifest()["stacks"][name]["releaseSha256"], "release_template_binding")
    return body, document


def live_digest(cf: Any, stack_id: str, change_set: str | None = None) -> str:
    request: dict[str, Any] = {"StackName": stack_id}
    if change_set:
        request["ChangeSetName"] = change_set
    else:
        request["TemplateStage"] = "Original"
    body = cf.get_template(**request)["TemplateBody"]
    return sha(templates.canonical(json.loads(body) if isinstance(body, str) else body))


def stack_states(cf: Any) -> dict[str, str]:
    """Each stack is on its base (P6-002) or release (P6-009) template, in release order:
    SecurityFoundation, then Application, then HostedRuntime (through the pipeline)."""
    states = {}
    for name in STACKS:
        binding = manifest()["stacks"][name]
        current = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        require(current["StackStatus"] in STABLE, "stack_not_stable")
        require(current.get("RoleARN") == binding["roleArn"], "stack_execution_role_changed")
        digest = live_digest(cf, binding["id"])
        before = {binding["baseSha256"], *binding.get("supersededSha256", [])}
        require(digest in before | {binding["releaseSha256"]}, "stack_template_drift")
        states[name] = "release" if digest == binding["releaseSha256"] else "base"
    flags = [states[name] == "release" for name in STACKS]
    require(flags == sorted(flags, reverse=True), "release_order")
    return states


def parameter_values(cf: Any, name: str) -> dict[str, Any]:
    stack = cf.describe_stacks(StackName=manifest()["stacks"][name]["id"])["Stacks"][0]
    return {p["ParameterKey"]: p.get("ParameterValue") for p in stack["Parameters"]}


def boundary_characters(document: dict[str, Any]) -> int:
    return len(re.sub(r"\s", "", json.dumps(document, separators=(",", ":"))))


PSEUDO = {"AWS::Partition": "aws", "AWS::AccountId": ACCOUNT, "AWS::Region": "us-east-1"}
NO_VALUE = object()


def resolve(value: Any) -> Any:
    """Resolve the intrinsics RuntimeBoundary uses, as IAM stores them. Parameters become fixed
    placeholders: both templates hold the same SES statements, so they cancel in a difference.
    Conditions take their true branch (the sandbox recipient is set)."""
    if isinstance(value, list):
        return [r for r in (resolve(v) for v in value) if r is not NO_VALUE]
    if not isinstance(value, dict):
        return value
    if set(value) == {"Ref"}:
        name = value["Ref"]
        if name == "AWS::NoValue":
            return NO_VALUE
        return PSEUDO.get(name, f"<{name}>")
    if set(value) == {"Fn::Sub"}:
        return re.sub(r"\$\{([^}]+)\}", lambda m: PSEUDO[m.group(1)], value["Fn::Sub"])
    if set(value) == {"Fn::Join"}:
        separator, parts = value["Fn::Join"]
        return separator.join(str(resolve(p)) for p in parts)
    if set(value) == {"Fn::If"}:
        return resolve(value["Fn::If"][1])
    require(not any(k.startswith("Fn::") for k in value), "unsupported_intrinsic")
    return {k: resolve(v) for k, v in value.items()}


def template_boundary_characters(template: dict[str, Any]) -> int:
    policy = template["Resources"]["RuntimeBoundary"]["Properties"]["PolicyDocument"]
    resolved: dict[str, Any] = resolve(policy)
    return boundary_characters(resolved)


def boundary_growth(current_template: dict[str, Any]) -> int:
    """Characters the release template adds to RuntimeBoundary over the one the stack runs
    (the live P6-002 template, or a superseded release applied first)."""
    _, release = release_template("SecurityFoundation")
    return template_boundary_characters(release) - template_boundary_characters(current_template)


def boundary_document(iam: Any) -> tuple[list[dict[str, Any]], str, dict[str, Any]]:
    versions = iam.list_policy_versions(PolicyArn=RUNTIME_BOUNDARY)["Versions"]
    default = next(v for v in versions if v["IsDefaultVersion"])
    document = iam.get_policy_version(PolicyArn=RUNTIME_BOUNDARY, VersionId=default["VersionId"])[
        "PolicyVersion"
    ]["Document"]
    if isinstance(document, str):
        from urllib.parse import unquote

        document = json.loads(unquote(document))
    return versions, default["VersionId"], document


def boundary_has_staff(document: dict[str, Any]) -> bool:
    found = [s for s in document["Statement"] if "cognito-idp" in json.dumps(s)]
    require(len(found) <= 1, "runtime_boundary_cognito_statements")
    if not found:
        return False
    statement = found[0]
    require(
        statement.get("Sid") == templates.SID
        and statement.get("Effect") == "Allow"
        and statement.get("Action") == templates.ACTIONS
        and statement.get("Resource")
        == f"arn:aws:cognito-idp:us-east-1:{ACCOUNT}:userpool/{templates.USER_POOL_ID}",
        "runtime_boundary_cognito_statement",
    )
    return True


def preflight(session: Any, config: Any) -> dict[str, Any]:
    cf = session.client("cloudformation", config=config)
    iam = session.client("iam", config=config)
    states = stack_states(cf)
    versions, default, document = boundary_document(iam)
    size = boundary_characters(document)
    growth = 0
    if states["SecurityFoundation"] == "base":
        # One more version on update (IAM keeps at most five) and the size quota.
        require(len(versions) <= 4, "runtime_boundary_version_limit")
        require(not boundary_has_staff(document), "runtime_boundary_base")
        body = cf.get_template(
            StackName=manifest()["stacks"]["SecurityFoundation"]["id"], TemplateStage="Original"
        )["TemplateBody"]
        growth = boundary_growth(json.loads(body) if isinstance(body, str) else body)
        require(size + growth <= MANAGED_POLICY_LIMIT, "runtime_boundary_quota")
    else:
        require(boundary_has_staff(document), "runtime_boundary_release")
    # The API derives its pool from the HostedRuntime issuer; IAM names the pool literally.
    issuer = parameter_values(cf, "HostedRuntime").get("CognitoIssuer")
    require(
        issuer == "https://cognito-idp.us-east-1.amazonaws.com/" + templates.USER_POOL_ID,
        "issuer_pool_mismatch",
    )
    pool = session.client("cognito-idp", config=config).describe_user_pool(
        UserPoolId=templates.USER_POOL_ID
    )["UserPool"]
    admin = pool.get("AdminCreateUserConfig", {})
    return {
        "stacks": states,
        "runtimeBoundary": {
            "versions": len(versions),
            "defaultVersion": default,
            "characters": size,
            "charactersAfterRelease": size + growth,
            "limit": MANAGED_POLICY_LIMIT,
        },
        # What invitees will experience; no addresses or message text are read.
        "userPool": {
            "adminCreateOnly": admin.get("AllowAdminCreateUserOnly"),
            "temporaryPasswordDays": admin.get("UnusedAccountValidityDays"),
            "emailSendingAccount": pool.get("EmailConfiguration", {}).get("EmailSendingAccount"),
            "usernameAttributes": pool.get("UsernameAttributes"),
        },
        "next": next((f"changeset {s}" for s in ORDER if states[s] == "base"), None),
    }


def classify(changes: dict[str, tuple[str, str]], step: str) -> dict[str, list[str]]:
    """Every change must be an expected entry, and every expected entry must be present."""
    expected = STEPS[step]
    unexpected = sorted(k for k, value in changes.items() if expected.get(k) != value)
    missing = sorted(set(expected) - set(changes))
    return {"unexpected": unexpected, "missing": missing}


def require_step_ready(cf: Any, step: str) -> None:
    states = stack_states(cf)
    position = ORDER.index(step)
    require(states[step] == "base", "step_already_released")
    require(all(states[name] == "release" for name in ORDER[:position]), "earlier_step_first")


def changeset(session: Any, config: Any, step: str, reference: str) -> dict[str, Any]:
    cf = session.client("cloudformation", config=config)
    require_step_ready(cf, step)
    binding = manifest()["stacks"][step]
    body, template = release_template(step)
    old = set(parameter_values(cf, step))
    require(set(template.get("Parameters", {})) == old, "parameter_set_changed")
    change_name = "p6-009-" + step.lower() + "-" + secrets.token_hex(4)
    request: dict[str, Any] = {
        "StackName": binding["id"],
        "ChangeSetName": change_name,
        "ChangeSetType": "UPDATE",
        "TemplateBody": body.decode(),
        "Parameters": [{"ParameterKey": key, "UsePreviousValue": True} for key in sorted(old)],
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
        "Description": reference,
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
    return {
        "step": step,
        "changeSetName": change_name,
        "changes": {k: {"action": a, "replacement": r} for k, (a, r) in sorted(changes.items())},
        **verdict,
        "nextIfReviewed": f"execute {step} {change_name}" if clean else None,
    }


def wait_for_stack(session: Any, config: Any, step: str) -> dict[str, Any]:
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
    # DescribeChangeSet does not report the execution role, so it is read back on the stack.
    stack = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
    require(stack.get("RoleARN") == binding["roleArn"], "stack_role_readback")
    require(live_digest(cf, binding["id"]) == binding["releaseSha256"], "release_template_readback")
    if step == "SecurityFoundation":
        _, _, document = boundary_document(session.client("iam", config=config))
        require(boundary_has_staff(document), "runtime_boundary_readback")
    return {"step": step, "status": status}


def execute(
    session: Any, config: Any, step: str, change_name: str, reference: str
) -> dict[str, Any]:
    require(
        re.fullmatch(r"p6-009-" + re.escape(step.lower()) + "-[0-9a-f]{8}", change_name),
        "change_set_name_binding",
    )
    require_fresh_credentials()
    cf = session.client("cloudformation", config=config)
    require_step_ready(cf, step)
    binding = manifest()["stacks"][step]
    change, changes, _ = change_set_changes(cf, binding["id"], change_name)
    require(
        change["Status"] == "CREATE_COMPLETE" and change["ExecutionStatus"] == "AVAILABLE",
        "change_set_not_executable",
    )
    # Recheck everything changeset reported: the exact release template, its parameter set
    # and values (all previous), and only the expected changes.
    verdict = classify(changes, step)
    require(not verdict["unexpected"] and not verdict["missing"], "change_set_not_as_expected")
    require(change.get("Description") == reference, "change_set_reference")
    require(
        live_digest(cf, binding["id"], change_name) == binding["releaseSha256"],
        "change_set_template",
    )
    _, release = release_template(step)
    definitions = release.get("Parameters", {})
    require(
        {p["ParameterKey"] for p in change.get("Parameters", [])} == set(definitions),
        "change_set_parameters",
    )
    previous = parameter_values(cf, step)
    for parameter in change.get("Parameters", []):
        key = parameter["ParameterKey"]
        if definitions[key].get("NoEcho"):  # reads back as '****'
            continue
        require(parameter.get("ParameterValue") == previous.get(key), "change_set_parameter_value")
    cf.execute_change_set(StackName=binding["id"], ChangeSetName=change_name)
    return wait_for_stack(session, config, step)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("preflight")
    sub.add_parser("changeset").add_argument("step", choices=ORDER)
    run = sub.add_parser("execute")
    run.add_argument("step", choices=ORDER)
    run.add_argument("name")
    sub.add_parser("wait").add_argument("step", choices=ORDER)
    args = parser.parse_args()
    require(REFERENCE.fullmatch(args.reference), "approval_reference")
    session, config = aws()
    if args.action == "preflight":
        result = preflight(session, config)
    elif args.action == "changeset":
        result = changeset(session, config, args.step, args.reference)
    elif args.action == "execute":
        result = execute(session, config, args.step, args.name, args.reference)
    else:
        result = wait_for_stack(session, config, args.step)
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
