"""Prepare the combined-release templates (main 28a3921). This module makes no AWS calls.

Inputs are the committed Phase 4 candidates, which were verified identical to the live
stacks on 9 December 2026, and a canonical snapshot of the live Processing stack. Each
output is its input plus only the release deltas listed in DELTAS. No address, secret or
digest value is committed: the sandbox recipient, image digest and worker package key
are deploy-time parameters.

    python release_templates.py          # rewrite release/*.release.template.json
    python release_templates.py --check  # fail if the committed outputs are stale
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

if not __debug__:
    raise SystemExit("release_templates checks use assert; do not run with python -O")

HERE = Path(__file__).resolve().parent
RELEASE = "28a392117776ff6a83c3d9caaa7ff0c12abb0658"
BASES = {
    "Application": (
        "phase4/Application.candidate.template.json",
        "6f7fd76497d718474a7655e9696fcae3e17ef26a5a5503aa233ede3141ea3669",
    ),
    "SecurityFoundation": (
        "phase4/SecurityFoundation.candidate.template.json",
        "15f4bcc3330f2251287f4bfc668e4c1a37ab370632d10a204cfa70f5a6fe531b",
    ),
    "HostedRuntime": (
        "phase4/HostedRuntime.candidate.template.json",
        "e79fc142eacc5398e5bb2cd68d4d42d2fbadf7a6a5e5a3c8ff15a317823872c4",
    ),
    "Processing": (
        "release/Processing.live.template.json",
        "62aca37942e33772dc86e69759fc4306ada4998bc5ddd75c2acc2512daadcaf8",
    ),
}
DELTAS = {
    "Application": {"DemoApiRoleDefaultPolicy5BF8A044"},
    "SecurityFoundation": {"RuntimeBoundary"},
    "HostedRuntime": {"ApiTask"},
    "Processing": {
        "Worker11F36D0F",
        "UploadCleanup938E33F2",
        "WorkerRoleDefaultPolicy1750E153",
        "UploadCleanupSchedule66CEE25C",
        "WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661",
    },
}
COLLECTIONS = {
    "Fn::Sub": "arn:${AWS::Partition}:rekognition:us-east-1:${AWS::AccountId}:collection/marathon-*"
}
# Same statement shapes as main's CDK (application-stack, bootstrap-plan, processing-stack).
API_FACE = {
    "Action": ["rekognition:IndexFaces", "rekognition:SearchFaces", "rekognition:DeleteFaces"],
    "Effect": "Allow",
    "Resource": COLLECTIONS,
}
WORKER_FACE = {
    "Action": [
        "rekognition:CreateCollection",
        "rekognition:IndexFaces",
        "rekognition:DeleteFaces",
        "rekognition:DeleteCollection",
    ],
    "Effect": "Allow",
    "Resource": COLLECTIONS,
}
BOUNDARY_FACE = {
    "Sid": "FaceCollections",
    "Effect": "Allow",
    "Action": [
        "rekognition:CreateCollection",
        "rekognition:IndexFaces",
        "rekognition:SearchFaces",
        "rekognition:DeleteFaces",
        "rekognition:DeleteCollection",
    ],
    "Resource": COLLECTIONS,
}
SANDBOX_PARAMETER = {
    "Type": "String",
    "NoEcho": True,
    "Default": "",
    # A plain address; no wildcard, so it can name only one exact SES identity.
    "MaxLength": 254,
    # No IAM policy variable characters ($ { }) and no wildcards (* ?).
    "AllowedPattern": "^$|^[^@\\s<>\"',;*?${}]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$",
    "Description": (
        "Development SES sandbox only: one verified recipient identity the API may send "
        "login codes to. Empty means none. Supplied at deployment; never committed."
    ),
}
SANDBOX_CONDITION = {"Fn::Not": [{"Fn::Equals": [{"Ref": "SandboxRecipientAddress"}, ""]}]}
SANDBOX_IDENTITY = {
    "Fn::If": [
        "HasSandboxRecipient",
        {
            "Fn::Join": [
                "",
                [
                    "arn:",
                    {"Ref": "AWS::Partition"},
                    ":ses:us-east-1:",
                    {"Ref": "AWS::AccountId"},
                    ":identity/",
                    {"Ref": "SandboxRecipientAddress"},
                ],
            ]
        },
        {"Ref": "AWS::NoValue"},
    ]
}
FACE_THRESHOLD_PATTERN = "^$|^(100(\\.0{1,2})?|[5-9][0-9](\\.[0-9]{1,2})?)$"
CURRENT_API_TASK = "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:4"
# Parameters and conditions each release template adds (nothing else may be added).
ADDED = {
    "Application": ({"SandboxRecipientAddress"}, {"HasSandboxRecipient"}),
    "SecurityFoundation": ({"SandboxRecipientAddress"}, {"HasSandboxRecipient"}),
    "HostedRuntime": (
        {"FaceProvider", "FaceMatchThreshold", "PaymentTestMode"},
        {"HasFaceMatchThreshold"},
    ),
    "Processing": ({"WorkerPackageKey"}, set()),
}
# Parameters whose definition the release changes (all others must stay identical).
CHANGED_PARAMETERS = {"HostedRuntime": {"Phase4PreviousApiTaskArn"}}
# Live operational state found on 9 December 2026 (set outside CloudFormation in Phase 3).
# Recording it here keeps an update from silently switching processing off.
WORKER_MAX_CONCURRENCY = 8


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def load_bases() -> dict[str, Any]:
    bases = {}
    for name, (path, expected) in BASES.items():
        document = json.loads((HERE / path).read_bytes())
        if sha256(canonical(document)) != expected:
            raise ValueError("base_hash_mismatch:" + name)
        bases[name] = document
    return bases


def statements(resource: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = resource["Properties"]["PolicyDocument"]["Statement"]
    return result


def add_sandbox_recipient(template: dict[str, Any], statement_list: list[dict[str, Any]]) -> None:
    template["Parameters"]["SandboxRecipientAddress"] = copy.deepcopy(SANDBOX_PARAMETER)
    template.setdefault("Conditions", {})["HasSandboxRecipient"] = copy.deepcopy(SANDBOX_CONDITION)
    by_sid = {s.get("Sid"): s for s in statement_list}
    allow, deny = by_sid["OnlyLoginSender"], by_sid["DenyOtherSendingResources"]
    assert allow["Effect"] == "Allow" and deny["Effect"] == "Deny"
    assert allow["Condition"]["StringEquals"]["ses:FromAddress"] == {"Ref": "SenderAddress"}
    assert len(allow["Resource"]) == 2 and allow["Resource"] == deny["NotResource"]
    allow["Resource"].append(copy.deepcopy(SANDBOX_IDENTITY))
    deny["NotResource"].append(copy.deepcopy(SANDBOX_IDENTITY))


def prepare(bases: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(bases)

    application = out["Application"]
    api_policy = statements(application["Resources"]["DemoApiRoleDefaultPolicy5BF8A044"])
    api_policy.append(copy.deepcopy(API_FACE))
    add_sandbox_recipient(application, api_policy)

    foundation = out["SecurityFoundation"]
    boundary = statements(foundation["Resources"]["RuntimeBoundary"])
    assert foundation["Resources"]["RuntimeBoundary"]["Properties"]["ManagedPolicyName"] == (
        "RuntimeBoundary"
    )
    position = [s.get("Sid") for s in boundary].index("OnlyUploadAssumption")
    boundary.insert(position, copy.deepcopy(BOUNDARY_FACE))
    add_sandbox_recipient(foundation, boundary)

    runtime = out["HostedRuntime"]
    runtime["Parameters"]["FaceProvider"] = {
        "Type": "String",
        "Default": "disabled",
        "AllowedValues": ["disabled", "rekognition"],
        "Description": "P4-008 face provider for the API. Searches also need a threshold.",
    }
    runtime["Parameters"]["FaceMatchThreshold"] = {
        "Type": "String",
        "Default": "",
        "AllowedPattern": FACE_THRESHOLD_PATTERN,
        "Description": "Recorded similarity threshold (50-100). Empty refuses searches.",
    }
    runtime["Parameters"]["PaymentTestMode"] = {
        "Type": "String",
        "Default": "false",
        "AllowedValues": ["false", "true"],
        "Description": "P5-002 free test-mode payment adapter; development stack only.",
    }
    # The service stays on the running revision 4 until the migration has passed
    # (Phase4ActivateApi=false); the new revision is registered alongside it.
    previous = runtime["Parameters"]["Phase4PreviousApiTaskArn"]
    assert previous["AllowedValues"] == [CURRENT_API_TASK.rsplit(":", 1)[0] + ":3"]
    previous["AllowedValues"] = [CURRENT_API_TASK]
    runtime["Conditions"]["HasFaceMatchThreshold"] = {
        "Fn::Not": [{"Fn::Equals": [{"Ref": "FaceMatchThreshold"}, ""]}]
    }
    container = runtime["Resources"]["ApiTask"]["Properties"]["ContainerDefinitions"][0]
    names = [e["Name"] for e in container["Environment"]]
    assert ("MARATHON_ENVIRONMENT", "development") in [
        (e["Name"], e["Value"]) for e in container["Environment"]
    ]
    assert not {"MARATHON_FACE_PROVIDER", "MARATHON_PAYMENT_TEST_MODE"} & set(names)
    container["Environment"] += [
        {"Name": "MARATHON_FACE_PROVIDER", "Value": {"Ref": "FaceProvider"}},
        {
            "Fn::If": [
                "HasFaceMatchThreshold",
                {"Name": "MARATHON_FACE_MATCH_THRESHOLD", "Value": {"Ref": "FaceMatchThreshold"}},
                {"Ref": "AWS::NoValue"},
            ]
        },
        {"Name": "MARATHON_PAYMENT_TEST_MODE", "Value": {"Ref": "PaymentTestMode"}},
    ]

    processing = out["Processing"]
    resources = processing["Resources"]
    processing["Parameters"]["WorkerPackageKey"] = {
        "Type": "String",
        "AllowedPattern": "^[a-f0-9]{64}\\.zip$",
        "Description": "SHA-256-named worker package in the CDK assets bucket (main's worker).",
    }
    for name in ("Worker11F36D0F", "UploadCleanup938E33F2"):
        properties = resources[name]["Properties"]
        assert properties["ReservedConcurrentExecutions"] == 0
        properties["Code"]["S3Key"] = {"Ref": "WorkerPackageKey"}
        del properties["ReservedConcurrentExecutions"]
    statements(resources["WorkerRoleDefaultPolicy1750E153"]).append(copy.deepcopy(WORKER_FACE))
    target = resources["UploadCleanupSchedule66CEE25C"]["Properties"]
    parts = target["Targets"][0]["Input"]["Fn::Join"][1]
    assert parts[-1].endswith('"purge_deleted_photos":true,"purge_limit":25}')
    parts[-1] = parts[-1][:-1] + ',"purge_face_data":true}'
    assert target["State"] == "DISABLED"
    target["State"] = "ENABLED"
    mapping = resources["WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661"][
        "Properties"
    ]
    assert mapping["Enabled"] is False and mapping["BatchSize"] == 1
    mapping["Enabled"] = True
    mapping["ScalingConfig"] = {"MaximumConcurrency": WORKER_MAX_CONCURRENCY}
    return out


def verify(bases: dict[str, Any], outputs: dict[str, Any]) -> None:
    """Only the listed resources, parameters and conditions may differ from each base."""
    for name, output in outputs.items():
        base = bases[name]
        changed = {
            key
            for key in set(base["Resources"]) | set(output["Resources"])
            if base["Resources"].get(key) != output["Resources"].get(key)
        }
        assert changed == DELTAS[name], (name, sorted(changed))
        assert set(base["Resources"]) == set(output["Resources"]), name
        for field in set(base) | set(output):
            if field not in {"Resources", "Parameters", "Conditions"}:
                assert base.get(field) == output.get(field), (name, field)
        for index, section in enumerate(("Parameters", "Conditions")):
            added = set(output.get(section, {})) - set(base.get(section, {}))
            assert added == ADDED[name][index], (name, section, sorted(added))
            old, new = base.get(section, {}), output.get(section, {})
            allowed = CHANGED_PARAMETERS.get(name, set()) if section == "Parameters" else set()
            assert all(new[key] == value for key, value in old.items() if key not in allowed), (
                name,
                section,
            )


def output_path(name: str) -> Path:
    return HERE / "release" / (name + ".release.template.json")


def build() -> dict[str, bytes]:
    bases = load_bases()
    outputs = prepare(bases)
    verify(bases, outputs)
    # Compact canonical JSON keeps every template under the 51,200-byte TemplateBody limit.
    return {name: canonical(doc) for name, doc in outputs.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = build()
    stale = [
        name
        for name, data in files.items()
        if not output_path(name).is_file() or output_path(name).read_bytes() != data
    ]
    if args.check:
        print(json.dumps({"releaseTemplatesCurrent": not stale, "stale": stale}))
        return 1 if stale else 0
    for name, data in files.items():
        output_path(name).write_bytes(data)
    print(
        json.dumps(
            {name: sha256(canonical(json.loads(d))) for name, d in files.items()},
            indent=1,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
