"""P6-009 staff invitations: the release templates. This module makes no AWS calls.

Input: the P6-002 part 2 release templates, which every hosted development stack runs
(hash-pinned by the P6-002 release.json). Each output is its input plus only these deltas:

- SecurityFoundation: RuntimeBoundary allows cognito-idp:AdminGetUser and AdminCreateUser on
  the one dashboard user pool (statement StaffProvisioning). The boundary is a ceiling: the
  worker and upload roles gain nothing.
- Application: the API role is granted those two actions on that pool (StaffProvisioning).
- HostedRuntime: the API task sets MARATHON_STAFF_PROVISIONING=cognito and
  MARATHON_STAFF_INVITE_EMAIL=cognito, so invited staff are created in the pool and Cognito
  emails them a temporary password from its own sender (owner decision, 12 December 2026).

No parameter, condition or other resource changes. Main's CDK synthesizes the Application
and HostedRuntime outputs exactly (infra/test/p6-001-release.test.ts); SecurityFoundation is
not a CDK stack. The operator applies SecurityFoundation and Application (staff_deploy.py);
HostedRuntime rides with the next API image through the P6-002 pipeline (deploy.py).

    python staff_templates.py          # rewrite release/
    python staff_templates.py --check  # fail if the committed outputs are stale
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "p6-002" / "release"
OUT = HERE / "release"
STACKS = ("SecurityFoundation", "Application", "HostedRuntime")
USER_POOL_ID = "us-east-1_EDbCcjuDb"
ACTIONS = ["cognito-idp:AdminGetUser", "cognito-idp:AdminCreateUser"]
SID = "StaffProvisioning"
DELTAS = {
    "SecurityFoundation": {"RuntimeBoundary"},
    "Application": {"DemoApiRoleDefaultPolicy5BF8A044"},
    "HostedRuntime": {"ApiTask"},
}
BOUNDARY_STATEMENT = {
    "Sid": SID,
    "Effect": "Allow",
    "Action": ACTIONS,
    "Resource": {
        "Fn::Sub": "arn:${AWS::Partition}:cognito-idp:us-east-1:${AWS::AccountId}:userpool/"
        + USER_POOL_ID
    },
}
# CDK's formatArn output for the same ARN (Application is a CDK stack).
API_STATEMENT = {
    "Action": ACTIONS,
    "Effect": "Allow",
    "Resource": {
        "Fn::Join": [
            "",
            [
                "arn:",
                {"Ref": "AWS::Partition"},
                ":cognito-idp:us-east-1:",
                {"Ref": "AWS::AccountId"},
                ":userpool/" + USER_POOL_ID,
            ],
        ]
    },
    "Sid": SID,
}
ENVIRONMENT = [
    {"Name": "MARATHON_STAFF_PROVISIONING", "Value": "cognito"},
    {"Name": "MARATHON_STAFF_INVITE_EMAIL", "Value": "cognito"},
]
OPERATION = (
    "P6-009 staff invitations: the API may look up and create invited staff in the dashboard"
    " Cognito pool; Cognito emails the temporary password"
)


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def statements(resource: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = resource["Properties"]["PolicyDocument"]["Statement"]
    return result


def prepare(bases: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(bases)

    boundary = statements(out["SecurityFoundation"]["Resources"]["RuntimeBoundary"])
    require(not any("cognito-idp" in json.dumps(s) for s in boundary), "boundary_already_cognito")
    sids = [s.get("Sid") for s in boundary]
    # Before the closing deny, beside the other runtime allowances.
    boundary.insert(sids.index("NoIdentityAdministration"), copy.deepcopy(BOUNDARY_STATEMENT))

    api = statements(out["Application"]["Resources"]["DemoApiRoleDefaultPolicy5BF8A044"])
    require(not any("cognito-idp" in json.dumps(s) for s in api), "api_already_cognito")
    api.append(copy.deepcopy(API_STATEMENT))

    task = out["HostedRuntime"]["Resources"]["ApiTask"]["Properties"]
    container = task["ContainerDefinitions"][0]
    environment = container["Environment"]
    names = [e.get("Name") if isinstance(e, dict) else None for e in environment]
    require(not any(str(n).startswith("MARATHON_STAFF_") for n in names), "environment_present")
    position = names.index("MARATHON_FACE_PROVIDER") + 1
    environment[position:position] = copy.deepcopy(ENVIRONMENT)
    return out


def verify(bases: dict[str, Any], outputs: dict[str, Any]) -> None:
    """Only the listed resources differ; every other section is identical."""
    for name, output in outputs.items():
        base = bases[name]
        require(set(base) == set(output), "sections:" + name)
        for section in base:
            if section != "Resources":
                require(base[section] == output[section], f"section_changed:{name}:{section}")
        resources = set(base["Resources"]) | set(output["Resources"])
        changed = {k for k in resources if base["Resources"].get(k) != output["Resources"].get(k)}
        require(changed == DELTAS[name], "resources_changed:" + name)
        require(set(base["Resources"]) == set(output["Resources"]), "resources_added:" + name)


def build() -> dict[str, bytes]:
    manifest = json.loads((BASE / "release.json").read_bytes())
    bases = {}
    for name in STACKS:
        document = json.loads((BASE / f"{name}.release.template.json").read_bytes())
        require(
            sha256(canonical(document)) == manifest["stacks"][name]["releaseSha256"],
            "base_hash_mismatch:" + name,
        )
        bases[name] = document
    outputs = prepare(bases)
    verify(bases, outputs)
    files = {f"{name}.release.template.json": canonical(doc) for name, doc in outputs.items()}
    require(all(len(data) <= 51_200 for data in files.values()), "template_body_limit")
    release = copy.deepcopy(manifest)
    release["operation"] = OPERATION
    for name in STACKS:
        stack = release["stacks"][name]
        stack["baseSha256"] = stack["releaseSha256"]
        stack["releaseSha256"] = sha256(files[f"{name}.release.template.json"])
    files["release.json"] = canonical(release)
    return files


def stale() -> list[str]:
    files = build()
    return [n for n, d in files.items() if not (OUT / n).is_file() or (OUT / n).read_bytes() != d]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = build()
    if args.check:
        outdated = stale()
        print(json.dumps({"releaseTemplatesCurrent": not outdated, "stale": outdated}))
        return 1 if outdated else 0
    OUT.mkdir(exist_ok=True)
    for name, data in files.items():
        (OUT / name).write_bytes(data)
    print(json.dumps({n: sha256(d) for n, d in files.items()}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
