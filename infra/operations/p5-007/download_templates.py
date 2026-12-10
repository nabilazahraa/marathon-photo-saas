"""Prepare the P5-007 download role release templates. This module makes no AWS calls.

Inputs are the P6-001 release templates, which the hosted development stack has run since
9 December 2026 (hash-pinned below). Each output is its input plus only the deltas listed
in DELTAS, ADDED and CHANGED_PARAMETERS:

- SecurityFoundation: a new DownloadRole (reads originals only, assumable only by the API
  role, under RuntimeBoundary) and RuntimeBoundary letting the runtime assume it. The role
  lives here, not in the Application stack, because the CDK execution role may create only
  the three existing runtime roles and its ExecutionBoundary has no room left under the
  6,144-character managed policy quota for a fourth (owner decision, 11 December 2026).
- Application: the API role may assume the download role.
- HostedRuntime: MARATHON_DOWNLOAD_ROLE_ARN on the API task; the holding and rollback
  revision moves from 4 to 5 (the revision the service runs before this release).

Main's CDK synthesizes the Application and HostedRuntime outputs exactly
(infra/test/p6-001-release.test.ts). SecurityFoundation is not a CDK stack.

    python download_templates.py          # rewrite release/*.release.template.json
    python download_templates.py --check  # fail if the committed outputs are stale
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

if not __debug__:
    raise SystemExit("download_templates checks use assert; do not run with python -O")

HERE = Path(__file__).resolve().parent
P6_RELEASE = HERE.parent / "p6-001" / "release"
# The P6-001 release templates (release.json releaseSha256), live since 9 December 2026.
BASES = {
    "SecurityFoundation": "61ff46675445bba399a0077c6925b507232fc67c7fead663c30f444f94dcff22",
    "Application": "32cc98c032f1f8e603fce040d0727886317bca18abae86c253f4b6c71c674788",
    "HostedRuntime": "447e547303d9c5d78e7c560850ffb663144b830cd44ed2429a25ca2ea6329d76",
}
DELTAS = {
    "SecurityFoundation": {"RuntimeBoundary", "DownloadRole"},
    "Application": {"DemoApiRoleDefaultPolicy5BF8A044"},
    "HostedRuntime": {"ApiTask"},
}
NEW_RESOURCES = {"SecurityFoundation": {"DownloadRole"}}
# Parameters and conditions each release template adds (nothing else may be added).
ADDED: dict[str, tuple[set[str], set[str]]] = {
    "SecurityFoundation": (set(), set()),
    "Application": (set(), set()),
    "HostedRuntime": (set(), set()),
}
# Parameters whose definition the release changes (all others must stay identical).
CHANGED_PARAMETERS = {"HostedRuntime": {"Phase4PreviousApiTaskArn"}}
# Top-level template sections a release may add.
ADDED_SECTIONS = {"SecurityFoundation": {"Outputs"}}

ROLE_NAME = "MarathonPhotoDev-Download"
ROLE_PATH = "/marathon-photo/dev/"
DOWNLOAD_ROLE_SUB = {
    "Fn::Sub": "arn:${AWS::Partition}:iam::${AWS::AccountId}:role/marathon-photo/dev/" + ROLE_NAME
}
API_ROLE_SUB = {
    "Fn::Sub": "arn:${AWS::Partition}:iam::${AWS::AccountId}:role/marathon-photo/dev/"
    "MarathonPhotoDev-DemoApi"
}
UPLOAD_ROLE_SUB = {
    "Fn::Sub": "arn:${AWS::Partition}:iam::${AWS::AccountId}:role/marathon-photo/dev/"
    "MarathonPhotoDev-Upload"
}
# CDK's formatArn output for the same ARN (Application and HostedRuntime are CDK stacks).
DOWNLOAD_ROLE_JOIN = {
    "Fn::Join": [
        "",
        [
            "arn:",
            {"Ref": "AWS::Partition"},
            ":iam::",
            {"Ref": "AWS::AccountId"},
            ":role/marathon-photo/dev/" + ROLE_NAME,
        ],
    ]
}
ORIGINALS_OBJECTS = {
    "Fn::Join": [
        "",
        [{"Fn::ImportValue": "MarathonPhotoDev:Storage:v1:OriginalsBucketArn"}, "/originals/*"],
    ]
}
DOWNLOAD_ROLE = {
    "Type": "AWS::IAM::Role",
    "Properties": {
        "RoleName": ROLE_NAME,
        "Path": ROLE_PATH,
        "Description": (
            "P5-007: the API assumes this with a per-event session policy to sign short-lived "
            "links to entitled originals; reads originals only."
        ),
        "MaxSessionDuration": 3600,
        "PermissionsBoundary": {"Ref": "RuntimeBoundary"},
        "AssumeRolePolicyDocument": {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": API_ROLE_SUB},
                    "Action": "sts:AssumeRole",
                }
            ],
        },
        "Policies": [
            {
                "PolicyName": "OriginalReadsOnly",
                "PolicyDocument": {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Sid": "OriginalReadsOnly",
                            "Effect": "Allow",
                            "Action": "s3:GetObject",
                            "Resource": ORIGINALS_OBJECTS,
                        }
                    ],
                },
            }
        ],
        "Tags": [
            {"Key": "env", "Value": "dev"},
            {"Key": "project", "Value": "marathon-photo"},
            {"Key": "task", "Value": "P5-007"},
        ],
    },
}
ASSUMPTION_SID = "OnlyUploadAndDownloadAssumption"
PREVIOUS_API_TASK = "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:4"
CURRENT_API_TASK = "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:5"
DOWNLOAD_ENVIRONMENT = {"Name": "MARATHON_DOWNLOAD_ROLE_ARN", "Value": DOWNLOAD_ROLE_JOIN}


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def base_path(name: str) -> Path:
    return P6_RELEASE / (name + ".release.template.json")


def load_bases() -> dict[str, Any]:
    bases = {}
    for name, expected in BASES.items():
        # Canonical form: a checkout may convert the committed file's line ending.
        document = json.loads(base_path(name).read_bytes())
        if sha256(canonical(document)) != expected:
            raise ValueError("base_hash_mismatch:" + name)
        bases[name] = document
    return bases


def statements(resource: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = resource["Properties"]["PolicyDocument"]["Statement"]
    return result


def prepare(bases: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(bases)

    foundation = out["SecurityFoundation"]
    resources = foundation["Resources"]
    assert "DownloadRole" not in resources
    boundary = statements(resources["RuntimeBoundary"])
    found = [s for s in boundary if s.get("Sid") == "OnlyUploadAssumption"]
    assert len(found) == 1
    assumption = found[0]
    assert assumption == {
        "Sid": "OnlyUploadAssumption",
        "Effect": "Allow",
        "Action": ["sts:AssumeRole"],
        "Resource": [UPLOAD_ROLE_SUB],
    }
    assumption["Sid"] = ASSUMPTION_SID
    assumption["Resource"].append(copy.deepcopy(DOWNLOAD_ROLE_SUB))
    # The boundary already allows s3:GetObject on originals/* (OriginalReads); the download
    # role needs no other boundary change.
    reads = [s for s in boundary if s.get("Sid") == "OriginalReads"]
    assert len(reads) == 1 and reads[0]["Action"] == ["s3:GetObject"]
    resources["DownloadRole"] = copy.deepcopy(DOWNLOAD_ROLE)
    assert "Outputs" not in foundation
    foundation["Outputs"] = {"DownloadRoleArn": {"Value": {"Fn::GetAtt": ["DownloadRole", "Arn"]}}}

    application = out["Application"]
    api_policy = statements(application["Resources"]["DemoApiRoleDefaultPolicy5BF8A044"])
    found = [s for s in api_policy if s.get("Action") == "sts:AssumeRole"]
    assert found == [
        {
            "Action": "sts:AssumeRole",
            "Effect": "Allow",
            "Resource": {"Fn::GetAtt": ["UploadRole66CFAE20", "Arn"]},
        }
    ]
    found[0]["Resource"] = [found[0]["Resource"], copy.deepcopy(DOWNLOAD_ROLE_JOIN)]

    runtime = out["HostedRuntime"]
    previous = runtime["Parameters"]["Phase4PreviousApiTaskArn"]
    assert previous["AllowedValues"] == [PREVIOUS_API_TASK]
    previous["AllowedValues"] = [CURRENT_API_TASK]
    container = runtime["Resources"]["ApiTask"]["Properties"]["ContainerDefinitions"][0]
    environment = container["Environment"]
    names = [e.get("Name") for e in environment]
    assert "MARATHON_DOWNLOAD_ROLE_ARN" not in names
    environment.insert(names.index("MARATHON_UPLOAD_ROLE_ARN") + 1, dict(DOWNLOAD_ENVIRONMENT))
    return out


def verify(bases: dict[str, Any], outputs: dict[str, Any]) -> None:
    """Only the listed resources, parameters, conditions and sections may differ."""
    for name, output in outputs.items():
        base = bases[name]
        changed = {
            key
            for key in set(base["Resources"]) | set(output["Resources"])
            if base["Resources"].get(key) != output["Resources"].get(key)
        }
        assert changed == DELTAS[name], (name, sorted(changed))
        added = set(output["Resources"]) - set(base["Resources"])
        assert added == NEW_RESOURCES.get(name, set()), (name, sorted(added))
        assert set(base["Resources"]) <= set(output["Resources"]), name
        for field in set(base) | set(output):
            if field in {"Resources", "Parameters", "Conditions"}:
                continue
            if field not in base:
                assert field in ADDED_SECTIONS.get(name, set()), (name, field)
                continue
            assert base.get(field) == output.get(field), (name, field)
        for index, section in enumerate(("Parameters", "Conditions")):
            new_keys = set(output.get(section, {})) - set(base.get(section, {}))
            assert new_keys == ADDED[name][index], (name, section, sorted(new_keys))
            old, new = base.get(section, {}), output.get(section, {})
            allowed = CHANGED_PARAMETERS.get(name, set()) if section == "Parameters" else set()
            assert set(old) <= set(new), (name, section)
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
    files = {name: canonical(doc) for name, doc in outputs.items()}
    assert all(len(data) <= 51_200 for data in files.values())
    return files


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
    output_path("x").parent.mkdir(exist_ok=True)
    for name, data in files.items():
        output_path(name).write_bytes(data)
    print(json.dumps({name: sha256(d) for name, d in files.items()}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
