"""Prepare local Phase 4 template candidates. This module makes no AWS calls.

Inputs are private read-only snapshots. Output templates contain references, never
sender or proxy values. Nothing in this file submits or executes an operation.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

ACCOUNT = "089296488629"
REGION = "us-east-1"
RELEASE = "ba196f696d20f092024ed5a1fff34964c851cf1c"
SETTINGS = (
    f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:marathon-photo/dev/ses-settings-BseFEb"
)
KEY = f"arn:aws:kms:{REGION}:{ACCOUNT}:key/41383b40-e313-4657-8bce-8c9aa981def5"
API_ROLE = f"arn:aws:iam::{ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-DemoApi"
CONFIGURATION = "marathon-photo-dev-login"
BASELINES = {
    "Application": "f4dd33f660a9fe6347c83a9ea6c30695b6c88419f79c47f08e9737a5f0f4267b",
    "SecurityFoundation": "6d4e322a464478094c744777b1a1d34a99cba30068d1aeed37c20b119a49ee7c",
    "HostedSecurity": "937d1893a1b7ce0c077a272e2d60a0a39e31a48d1ffc9687a3d36754f367fcc0",
    "HostedWebSessions": "83f9c1a956f9448ea8e20418fec1786e98839486dd18a7a7ceed69855c37ddc5",
    "HostedRuntime": "b2254f3f168bd1554e9330b486df0ceec240fbd9d08d3f66e4ba03940aaae736",
}
SES_TEMPLATE_SHA256 = "06f873e452ad1d7308dae84eaf7e9d4569bbd8c909262c3042fb2ce88b052d6a"


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def substitute(value: Any) -> Any:
    """Resolve only references specific to the reviewed existing-email SES stack."""
    if isinstance(value, list):
        return [substitute(item) for item in value]
    if isinstance(value, dict):
        if value == {"Ref": "LoginConfiguration"}:
            return CONFIGURATION
        if value == {"Ref": "RuntimeSettings"}:
            return SETTINGS
        if value == {"Fn::GetAtt": ["SettingsKey736D26B6", "Arn"]}:
            return KEY
        if "Fn::If" in value and value["Fn::If"][0] == "CreateDomainIdentity":
            return {"Ref": "SenderAddress"}
        return {name: substitute(item) for name, item in value.items()}
    return value


def prepare(baseline: Path, ses_path: Path, output: Path) -> dict[str, Any]:
    templates = {}
    for name, expected in BASELINES.items():
        doc = json.loads((baseline / (name + ".template.private.json")).read_bytes())
        if sha256(canonical(doc)) != expected:
            raise ValueError("baseline_hash_mismatch")
        templates[name] = doc
    ses_bytes = ses_path.read_bytes()
    if sha256(ses_bytes) != SES_TEMPLATE_SHA256:
        raise ValueError("reviewed_ses_template_hash_mismatch")
    templates["Ses"] = json.loads(ses_bytes)
    candidates = copy.deepcopy(templates)
    ses = candidates["Ses"]
    sender_parameter = copy.deepcopy(ses["Parameters"]["SenderAddress"])
    assert sender_parameter["NoEcho"] is True
    sending = substitute(
        ses["Resources"]["ApiSendingPolicyBF3B2C89"]["Properties"]["PolicyDocument"]
    )
    settings_read = substitute(
        ses["Resources"]["ExecutionSettingsReadPolicy9C74D039"]["Properties"]["PolicyDocument"]
    )

    # Existing CFN execution roles deny managed-policy attachments. Inline copies
    # keep their reviewed restrictions and require no change to those roles.
    application = candidates["Application"]
    application["Parameters"]["SenderAddress"] = sender_parameter
    application["Resources"]["DemoApiRoleDefaultPolicy5BF8A044"]["Properties"]["PolicyDocument"][
        "Statement"
    ].extend(copy.deepcopy(sending["Statement"]))

    foundation = candidates["SecurityFoundation"]
    foundation["Parameters"]["SenderAddress"] = copy.deepcopy(sender_parameter)
    runtime_boundary = next(
        item["Properties"]["PolicyDocument"]
        for item in foundation["Resources"].values()
        if item["Type"] == "AWS::IAM::ManagedPolicy"
        and item["Properties"].get("ManagedPolicyName") == "RuntimeBoundary"
    )
    api_ceiling = copy.deepcopy(sending["Statement"])
    for statement in api_ceiling:
        statement.setdefault("Condition", {}).setdefault("ArnEquals", {})["aws:PrincipalArn"] = (
            API_ROLE
        )
    runtime_boundary["Statement"].extend(api_ceiling)
    security = candidates["HostedSecurity"]
    security["Resources"]["TaskExecutionBoundary7AFE331D"]["Properties"]["PolicyDocument"][
        "Statement"
    ].extend(copy.deepcopy(settings_read["Statement"]))

    proxy_parameter = {
        "Type": "String",
        "NoEcho": True,
        "AllowedPattern": "^[A-Za-z0-9_-]{64}$",
        "Description": (
            "Private random 48-byte participant proxy value; never a CDK context or output"
        ),
    }
    ses["Parameters"]["ParticipantProxySecret"] = copy.deepcopy(proxy_parameter)
    parts = ses["Resources"]["RuntimeSettings"]["Properties"]["SecretString"]["Fn::Join"][1]
    assert parts[-1] == '"}'
    parts[-1:] = [
        '","MARATHON_PARTICIPANT_PROXY_SECRET":"',
        {"Ref": "ParticipantProxySecret"},
        '"}',
    ]

    runtime = candidates["HostedRuntime"]
    runtime["Parameters"]["Phase4ApiImageDigest"] = {
        "Type": "String",
        "AllowedPattern": "^sha256:[a-f0-9]{64}$",
    }
    previous_task = f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/marathon-photo-dev-api:3"
    runtime["Parameters"]["Phase4PreviousApiTaskArn"] = {
        "Type": "String",
        "AllowedValues": [previous_task],
    }
    runtime["Parameters"]["Phase4ActivateApi"] = {
        "Type": "String",
        "AllowedValues": ["false", "true"],
        "Default": "false",
    }
    runtime.setdefault("Conditions", {})["Phase4DatabaseReady"] = {
        "Fn::Equals": [{"Ref": "Phase4ActivateApi"}, "true"],
    }
    runtime["Resources"]["ApiService"]["Properties"]["TaskDefinition"] = {
        "Fn::If": ["Phase4DatabaseReady", {"Ref": "ApiTask"}, {"Ref": "Phase4PreviousApiTaskArn"}],
    }
    # Preserve the approved initializer image, bootstrap parameter and command.
    # Retain the old physical revision while CFN registers its replacement, so
    # the live service and rollback can continue to use revision 3.
    runtime["Resources"]["ApiTask"]["UpdateReplacePolicy"] = "Retain"
    task = runtime["Resources"]["ApiTask"]["Properties"]["ContainerDefinitions"][0]
    image = task["Image"]

    def image_ref(value: Any) -> Any:
        if value == {"Ref": "ApiImageDigest"}:
            return {"Ref": "Phase4ApiImageDigest"}
        if isinstance(value, dict):
            return {name: image_ref(item) for name, item in value.items()}
        if isinstance(value, list):
            return [image_ref(item) for item in value]
        return value

    task["Image"] = image_ref(image)
    task["Secrets"] = [
        {"Name": name, "ValueFrom": SETTINGS + ":" + name + "::"}
        for name in (
            "MARATHON_EMAIL_SENDER_ADDRESS",
            "MARATHON_SES_CONFIGURATION_SET",
            "MARATHON_PARTICIPANT_PROXY_SECRET",
        )
    ]
    runtime["Resources"]["TaskExecutionDefaultPolicy445A8B64"]["Properties"]["PolicyDocument"][
        "Statement"
    ].extend(copy.deepcopy(settings_read["Statement"]))
    web = candidates["HostedWebSessions"]
    web["Parameters"]["ParticipantProxySecret"] = copy.deepcopy(proxy_parameter)
    web["Parameters"]["ParticipantForwardedHops"] = {
        "Type": "Number",
        "AllowedValues": [1, 2, 3, 4, 5],
        "Description": (
            "Bounded measured hosting-edge hop count; activation must "
            "verify source and spoof resistance"
        ),
    }
    variables = web["Resources"]["Gen3App"]["Properties"]["ProductionEnvironment"][
        "EnvironmentVariables"
    ]
    variables.extend(
        [
            {
                "Key": "MARATHON_PARTICIPANT_PROXY_SECRET",
                "Value": {"Ref": "ParticipantProxySecret"},
                "Type": "SENSITIVE",
                "Scope": "ALL",
            },
            {
                "Key": "MARATHON_FORWARDED_HOPS",
                "Value": {"Fn::Sub": "${ParticipantForwardedHops}"},
                "Type": "PLAINTEXT",
                "Scope": "ALL",
            },
        ]
    )
    # HostedOrigin already pins this app's exact HTTPS URL. Runtime's historical
    # DashboardOrigin stays localhost for unchanged CORS/import/initializer bindings.
    origins = [
        value
        for value in runtime["Resources"]["HttpApi"]["Properties"]["CorsConfiguration"][
            "AllowOrigins"
        ]
        if isinstance(value, str) and value.startswith("https://")
    ]
    assert len(origins) == 1
    runtime["Parameters"]["ParticipantWebOrigin"] = {
        "Type": "String",
        "AllowedValues": origins,
        "Description": "Exact existing approved Gen3 origin; no additional origin",
    }
    for entry in task["Environment"]:
        if entry["Name"] == "MARATHON_ALLOWED_ORIGIN":
            entry["Value"] = {"Ref": "ParticipantWebOrigin"}

    allowed_changes = {
        "Application": {"DemoApiRoleDefaultPolicy5BF8A044"},
        "SecurityFoundation": {
            name
            for name, item in foundation["Resources"].items()
            if item["Type"] == "AWS::IAM::ManagedPolicy"
            and item["Properties"].get("ManagedPolicyName") == "RuntimeBoundary"
        },
        "HostedSecurity": {"TaskExecutionBoundary7AFE331D"},
        "HostedRuntime": {"ApiTask", "ApiService", "TaskExecutionDefaultPolicy445A8B64"},
        "HostedWebSessions": {"Gen3App"},
        "Ses": {"RuntimeSettings"},
    }
    output.mkdir(parents=True, exist_ok=True)
    artifacts = {}
    diffs = {}
    for name, candidate in candidates.items():
        original = templates[name]
        assert set(original["Resources"]) == set(candidate["Resources"])
        changed = {
            key
            for key in original["Resources"]
            if original["Resources"][key] != candidate["Resources"][key]
        }
        assert changed == allowed_changes[name], name
        for field in set(original) | set(candidate):
            if field not in {"Resources", "Parameters", "Conditions"}:
                assert original.get(field) == candidate.get(field), (name, field)
        for condition, value in original.get("Conditions", {}).items():
            assert candidate["Conditions"][condition] == value
        assert set(candidate.get("Conditions", {})) - set(original.get("Conditions", {})) == (
            {"Phase4DatabaseReady"} if name == "HostedRuntime" else set()
        )
        assert all(
            candidate["Parameters"][key] == value for key, value in original["Parameters"].items()
        )
        blob = canonical(candidate)
        assert len(blob) <= 51200
        assert not re.search(rb"[A-Za-z0-9_.+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", blob)
        filename = name + ".candidate.template.json"
        (output / filename).write_bytes(blob)
        artifacts[filename] = sha256(blob)
        diffs[name] = {
            "resourceCount": len(candidate["Resources"]),
            "added": [],
            "removed": [],
            "changed": sorted(changed),
            "templateBytes": len(blob),
        }
    result = {
        "status": "PREPARED_NOT_APPROVED_NOT_EXECUTABLE",
        "account": ACCOUNT,
        "region": REGION,
        "applicationSourceSha": RELEASE,
        "mainCi": "https://github.com/nabilazahraa/marathon-photo-saas/actions/runs/47899012500",
        "baselineCanonicalSha256": BASELINES,
        "reviewedSesTemplateSha256": SES_TEMPLATE_SHA256,
        "artifactSha256": artifacts,
        "resourceChanges": diffs,
        "sendingPolicy": (
            "Reviewed existing-email sending policy copied inline "
            "without action/resource/condition expansion; only API gets "
            "identity permission; shared boundary additions additionally "
            "require exact API PrincipalArn"
        ),
        "newResources": 0,
        "newSecrets": 0,
        "cloudFormationExecutionRolePolicyChanges": 0,
        "feedbackOperatorIdentityPolicyAdditions": 1,
        "expectedPhysicalReplacement": (
            "ApiTask only: a new immutable ECS task-definition revision "
            "with the existing service rolling in place; no "
            "service/app/network/data-store replacement"
        ),
        "deferred": [
            "CloudFormation drift metadata permissions and retry",
            "non-blocking monitoring and budget improvements",
            "processing pipeline deployment",
            "DNS",
            "SES production-access request",
        ],
        "remainingMandatoryBindings": [
            "API ARM64 image digest and local build provenance",
            "frontend source/artifact package hash",
            (
                "tested in-place 0017 to 0026 operator and exact "
                "backup/current-head/authority preflight"
            ),
            "trusted forwarding-source measurement/spoof check before activation",
            "complete staged operation/rollback manifest",
            "independent security review and QA of substantive delta",
            "exact-head human merge and grouped production_aws/outbound-test approval",
        ],
        "fixedCostChangeUsdPerMonth": 0,
        "existingSesEstimateUsdPerMonth": 2.80,
        "variableCosts": (
            "Existing image registry, frontend build/hosting, temporary "
            "ECS migration task/rollout overlap, SES and API/KMS usage; "
            "execution budget must be bounded in the final package"
        ),
    }
    feedback_policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "ExactPrivateLoginFeedbackHandling",
                "Effect": "Allow",
                "Action": [
                    "sqs:ReceiveMessage",
                    "sqs:DeleteMessage",
                    "sqs:ChangeMessageVisibility",
                    "sqs:GetQueueAttributes",
                ],
                "Resource": f"arn:aws:sqs:{REGION}:{ACCOUNT}:marathon-photo-dev-ses-feedback",
            }
        ],
    }
    (output / "feedback-operator.policy.json").write_bytes(canonical(feedback_policy))
    result["artifactSha256"]["feedback-operator.policy.json"] = sha256(canonical(feedback_policy))
    result["feedbackOperator"] = {
        "roleArn": f"arn:aws:iam::{ACCOUNT}:role/MarathonPhotoDevDeploymentOperator",
        "inlinePolicyName": "P4LoginFeedbackHandling",
        "currentRoleBoundary": (
            "none at recorded snapshot; recheck before any approved installation"
        ),
        "installation": "not authorized/not performed; preserve every existing operator policy",
    }
    (output / "preparation.json").write_bytes((json.dumps(result, indent=2) + "\n").encode())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-dir", type=Path, required=True)
    parser.add_argument("--ses-template", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args.baseline_dir, args.ses_template, args.output_dir)
    print(
        json.dumps(
            {
                "preparedOnly": True,
                "sourceSha": RELEASE,
                "resourceChanges": result["resourceChanges"],
                "newResources": 0,
                "awsCalls": 0,
            }
        )
    )
