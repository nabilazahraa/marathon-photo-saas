"""Prepare the P4-007 branding release templates. This module makes no AWS calls.

Inputs (hash-pinned): Application and HostedRuntime from the P6-002 part 2 release, which the
hosted development stack runs (P6-002 release.json), and SecurityFoundation from the P4-012
release (the P6-002 one plus PersonLabels; not yet deployed). Building on P4-012 keeps one
line of SecurityFoundation releases: deploying this template also applies P4-012's
PersonLabels, and it supersedes the P4-012 SecurityFoundation template. Each output is its
input plus only the deltas in DELTAS:

- SecurityFoundation: RuntimeBoundary gains BrandingObjects, s3:GetObject and s3:PutObject on
  branding/* in the originals bucket (same bucket and account condition as OriginalReads).
- Application: the API role gains BrandingObjects, the same two actions on branding/* in the
  originals bucket. The API re-encodes event logos and covers and stores them under
  branding/<org>/<event>/ (apps/api storage, P4-007); without these grants every branding
  upload and read answers 503 on the hosted stack.
- HostedRuntime: unchanged (copied so the release is a complete set).

Main's CDK synthesizes the Application output exactly (infra/test/p6-001-release.test.ts).
SecurityFoundation is not a CDK stack; lib/bootstrap-plan.ts carries the same statement for
hosted runtimes.

    python branding_templates.py          # rewrite release/*.release.template.json
    python branding_templates.py --check  # fail if the committed outputs are stale
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

if not __debug__:
    raise SystemExit("branding_templates checks use assert; do not run with python -O")

HERE = Path(__file__).resolve().parent
OUT = HERE / "release"
BASE_DIRS = {
    "SecurityFoundation": HERE.parent / "p4-012" / "release",
    "Application": HERE.parent / "p6-002" / "release",
    "HostedRuntime": HERE.parent / "p6-002" / "release",
}
# P4-012 SecurityFoundation (canonical sha256), then the P6-002 release.json releaseSha256.
BASES = {
    "SecurityFoundation": "207fa38b06eca462963fc5e7b98045752ef3129c4bfdc46df6fee924fa2ca34c",
    "Application": "003ac0277e56152f061db9a364cb7e39b451f598b8625abbbf05749a850d9daa",
    "HostedRuntime": "69ccbad0970af95059ca17bd5537eb8ad6587cdbeed30addaa48fd2a1affbd09",
}
API_POLICY = "DemoApiRoleDefaultPolicy5BF8A044"
DELTAS = {
    "SecurityFoundation": {"RuntimeBoundary"},
    "Application": {API_POLICY},
    "HostedRuntime": set(),
}
SID = "BrandingObjects"
OWN_BUCKETS = {
    "StringEquals": {
        "aws:RequestedRegion": "us-east-1",
        "s3:ResourceAccount": {"Fn::Sub": "${AWS::AccountId}"},
    }
}
BOUNDARY_BRANDING = {
    "Sid": SID,
    "Effect": "Allow",
    "Action": ["s3:GetObject", "s3:PutObject"],
    "Resource": {"Fn::Sub": "arn:${AWS::Partition}:s3:::marathonphotodev-originals*/branding/*"},
    "Condition": OWN_BUCKETS,
}
# CDK's output for originals.arnForObjects('branding/*') (Application is a CDK stack).
API_BRANDING = {
    "Action": ["s3:GetObject", "s3:PutObject"],
    "Effect": "Allow",
    "Resource": {
        "Fn::Join": [
            "",
            [{"Fn::ImportValue": "MarathonPhotoDev:Storage:v1:OriginalsBucketArn"}, "/branding/*"],
        ]
    },
    "Sid": SID,
}
ORIGINALS_READ_DENY = {
    "Action": ["s3:GetObject", "s3:GetObjectVersion"],
    "Effect": "Deny",
    "Resource": {
        "Fn::Join": [
            "",
            [{"Fn::ImportValue": "MarathonPhotoDev:Storage:v1:OriginalsBucketArn"}, "/originals/*"],
        ]
    },
}
# IAM managed policies: at most 6,144 non-whitespace characters after substitution. The
# boundary also embeds the NoEcho addresses: SenderAddress 4 times, SandboxRecipientAddress
# twice. Keep room for a sender of up to SENDER_ROOM and a recipient of up to RECIPIENT_ROOM
# characters (the values deployed on 12 December 2026 fit).
POLICY_QUOTA = 6144
SENDER_ROOM = 30
RECIPIENT_ROOM = 35
ADDRESS_RESERVE = 4 * SENDER_ROOM + 2 * RECIPIENT_ROOM
SUBSTITUTIONS = {"AWS::Partition": "aws", "AWS::Region": "us-east-1", "AWS::AccountId": "0" * 12}


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def load_bases() -> dict[str, Any]:
    bases = {}
    for name, expected in BASES.items():
        # Canonical form: a checkout may convert the committed file's line ending.
        document = json.loads((BASE_DIRS[name] / (name + ".release.template.json")).read_bytes())
        if sha256(canonical(document)) != expected:
            raise ValueError("base_hash_mismatch:" + name)
        bases[name] = document
    return bases


def statements(resource: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = resource["Properties"]["PolicyDocument"]["Statement"]
    return result


def resolved(value: Any) -> Any:
    """The policy as IAM stores it, with NoEcho address parameters left empty."""
    if isinstance(value, dict):
        if "Fn::Sub" in value:
            return re.sub(
                r"\$\{([^}]+)\}", lambda m: SUBSTITUTIONS.get(m.group(1), ""), value["Fn::Sub"]
            )
        if "Fn::Join" in value:
            return "".join(resolved(part) for part in value["Fn::Join"][1])
        if "Ref" in value:
            return SUBSTITUTIONS.get(value["Ref"], "")
        if "Fn::If" in value:
            return resolved(value["Fn::If"][1])
        return {key: resolved(item) for key, item in value.items()}
    if isinstance(value, list):
        return [resolved(item) for item in value]
    return value


def boundary_characters(foundation: dict[str, Any]) -> int:
    document = foundation["Resources"]["RuntimeBoundary"]["Properties"]["PolicyDocument"]
    return len(json.dumps(resolved(document), separators=(",", ":")))


def prepare(bases: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(bases)

    boundary = statements(out["SecurityFoundation"]["Resources"]["RuntimeBoundary"])
    assert not any(s.get("Sid") == SID for s in boundary)
    found = [i for i, s in enumerate(boundary) if s.get("Sid") == "OriginalMetadata"]
    assert len(found) == 1
    boundary.insert(found[0], copy.deepcopy(BOUNDARY_BRANDING))

    api_policy = statements(out["Application"]["Resources"][API_POLICY])
    assert not any(s.get("Sid") == SID for s in api_policy)
    found = [i for i, s in enumerate(api_policy) if s == ORIGINALS_READ_DENY]
    assert len(found) == 1
    api_policy.insert(found[0] + 1, copy.deepcopy(API_BRANDING))
    return out


def verify(bases: dict[str, Any], outputs: dict[str, Any]) -> None:
    """Only the listed resources differ, each by exactly the one added statement."""
    for name, output in outputs.items():
        base = bases[name]
        assert set(base) == set(output), name
        for field in base:
            if field != "Resources":
                assert base[field] == output[field], (name, field)
        assert set(base["Resources"]) == set(output["Resources"]), name
        changed = {
            key for key in base["Resources"] if base["Resources"][key] != output["Resources"][key]
        }
        assert changed == DELTAS[name], (name, sorted(changed))
        for key in changed:
            before = copy.deepcopy(base["Resources"][key])
            after = copy.deepcopy(output["Resources"][key])
            added = [s for s in statements(after) if s.get("Sid") == SID]
            assert len(added) == 1, (name, key)
            statements(after).remove(added[0])
            assert before == after, (name, key)
    room = POLICY_QUOTA - ADDRESS_RESERVE
    assert boundary_characters(outputs["SecurityFoundation"]) <= room, "runtime_boundary_quota"


def output_path(name: str) -> Path:
    return OUT / (name + ".release.template.json")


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
    OUT.mkdir(exist_ok=True)
    for name, data in files.items():
        output_path(name).write_bytes(data)
    print(json.dumps({name: sha256(d) for name, d in files.items()}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
