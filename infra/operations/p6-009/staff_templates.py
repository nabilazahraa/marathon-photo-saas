"""P6-009 staff invitations: the release templates. This module makes no AWS calls.

Inputs (hash-pinned): the P4-007 branding release templates, the newest line on main. Its
SecurityFoundation is P4-012's (P6-002 plus PersonLabels) plus BrandingObjects, its Application
is P6-002's plus BrandingObjects, and its HostedRuntime is P6-002's unchanged. Neither release
was deployed when this was built (the live stacks ran P6-002), so applying these templates also
applies those reviewed deltas, in the same resources. Each output is its input plus only:

- SecurityFoundation: RuntimeBoundary allows cognito-idp:AdminGetUser and AdminCreateUser on
  the one dashboard user pool (statement StaffProvisioning). The boundary is a ceiling: the
  worker and upload roles gain nothing. To fit IAM's 6,144-character managed policy quota,
  OriginalReads and VariantReads (both s3:GetObject under the same region and account
  condition) become one statement, ObjectReads, with both statements' resources: the same
  permissions in fewer characters (owner decision, 12 December 2026).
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
BASE = HERE.parent / "p4-007-branding" / "release"
# The live stacks' release (stack ids, roles, API service): P6-002 part 2.
LIVE = HERE.parent / "p6-002" / "release"
# Canonical sha256 of each input (the P4-007 branding release templates).
BASES = {
    "SecurityFoundation": "c7678e9fa3b245a7f9b14c347feccbb70f6105c370c16465e19a23317191fcc8",
    "Application": "ed084e60212709f8aac2e66dec33b7e2285c56a8d0abca0106f74330461c8281",
    "HostedRuntime": "69ccbad0970af95059ca17bd5537eb8ad6587cdbeed30addaa48fd2a1affbd09",
}
# Templates a stack may run before this release besides the live P6-002 one (manifest
# baseSha256): the undeployed P4-012 and P4-007 branding releases, if applied first.
SUPERSEDED = {
    "SecurityFoundation": [
        "207fa38b06eca462963fc5e7b98045752ef3129c4bfdc46df6fee924fa2ca34c",
        BASES["SecurityFoundation"],
    ],
    "Application": [BASES["Application"]],
    "HostedRuntime": [],
}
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


ACCOUNT_CONDITIONS = [
    {"StringEquals": {"aws:RequestedRegion": "us-east-1", "s3:ResourceAccount": account}}
    for account in ({"Fn::Sub": "${AWS::AccountId}"}, "089296488629")
]


def merge_reads(boundary: list[dict[str, Any]]) -> None:
    """OriginalReads and VariantReads into one ObjectReads statement, in OriginalReads' place.
    Both allow exactly s3:GetObject under the same condition (the account written two ways),
    so the merged statement allows exactly the union of their resources."""
    found = {s.get("Sid"): s for s in boundary if s.get("Sid") in {"OriginalReads", "VariantReads"}}
    require(set(found) == {"OriginalReads", "VariantReads"}, "read_statements")
    for statement in found.values():
        require(
            set(statement) == {"Sid", "Effect", "Action", "Resource", "Condition"}
            and statement["Effect"] == "Allow"
            and statement["Action"] == ["s3:GetObject"]
            and statement["Condition"] in ACCOUNT_CONDITIONS,
            "read_statement_shape",
        )
    originals, variants = found["OriginalReads"], found["VariantReads"]
    resources = [originals["Resource"]] + list(variants["Resource"])
    require(len(resources) == 3, "read_resources")
    merged = {
        "Sid": "ObjectReads",
        "Effect": "Allow",
        "Action": ["s3:GetObject"],
        "Resource": resources,
        "Condition": copy.deepcopy(originals["Condition"]),
    }
    boundary[boundary.index(originals)] = merged
    boundary.remove(variants)


def prepare(bases: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(bases)

    boundary = statements(out["SecurityFoundation"]["Resources"]["RuntimeBoundary"])
    require(not any("cognito-idp" in json.dumps(s) for s in boundary), "boundary_already_cognito")
    merge_reads(boundary)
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
    manifest = json.loads((LIVE / "release.json").read_bytes())
    bases, live = {}, {}
    for name in STACKS:
        document = json.loads((BASE / f"{name}.release.template.json").read_bytes())
        require(sha256(canonical(document)) == BASES[name], "base_hash_mismatch:" + name)
        bases[name] = document
        previous = json.loads((LIVE / f"{name}.release.template.json").read_bytes())
        require(
            sha256(canonical(previous)) == manifest["stacks"][name]["releaseSha256"],
            "live_hash_mismatch:" + name,
        )
        live[name] = previous
    outputs = prepare(bases)
    verify(bases, outputs)
    # Against the live P6-002 templates too, the change sets touch only the same resources.
    verify(live, outputs)
    files = {f"{name}.release.template.json": canonical(doc) for name, doc in outputs.items()}
    require(all(len(data) <= 51_200 for data in files.values()), "template_body_limit")
    release = copy.deepcopy(manifest)
    release["operation"] = OPERATION
    for name in STACKS:
        stack = release["stacks"][name]
        stack["baseSha256"] = stack["releaseSha256"]
        stack["supersededSha256"] = list(SUPERSEDED[name])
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
