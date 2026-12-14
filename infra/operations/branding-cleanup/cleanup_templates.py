"""Event branding cleanup: the release templates. This module makes no AWS calls.

The API now deletes an event's old logo or cover file once the event no longer points at it
(apps/api routers/events.py: after a Replace or a Remove commits). On the hosted stack the API
role may only read and write branding/*, so S3 refuses those deletes and old files stay in the
originals bucket. This release lets the API delete them.

Input (hash-pinned): the P6-010 release templates, the newest release on main. Each output is
its input plus only:

- SecurityFoundation: RuntimeBoundary's BrandingObjects statement allows s3:*Object instead of
  s3:GetObject and s3:PutObject, still only on branding/* in the originals bucket of this
  account and region. The boundary is close to IAM's 6,144-character limit, so the ceiling
  uses the shorter wildcard (owner decision, 14 December 2026): it is 17 characters shorter
  than before, where adding s3:DeleteObject would have made it 18 longer. The API role's own
  policy below still names its three actions exactly, and a boundary only limits.
- Application: the API role's BrandingObjects statement gains s3:DeleteObject (GetObject,
  PutObject, DeleteObject on branding/*). The originals/* read deny is kept.
- HostedRuntime: unchanged (copied so the release is a complete set).

Main's CDK synthesizes the Application and HostedRuntime outputs exactly
(infra/test/p6-001-release.test.ts). SecurityFoundation is not a CDK stack;
lib/bootstrap-plan.ts carries the same statement for hosted runtimes.

    python cleanup_templates.py          # rewrite release/
    python cleanup_templates.py --check  # fail if the committed outputs are stale
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "p6-010" / "release"
OUT = HERE / "release"
STACKS = ("SecurityFoundation", "Application", "HostedRuntime")
API_POLICY = "DemoApiRoleDefaultPolicy5BF8A044"
SID = "BrandingObjects"
DELTAS: dict[str, set[str]] = {
    "SecurityFoundation": {"RuntimeBoundary"},
    "Application": {API_POLICY},
    "HostedRuntime": set(),
}
BASE_ACTIONS = ["s3:GetObject", "s3:PutObject"]
BOUNDARY_ACTIONS = ["s3:*Object"]
API_ACTIONS = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
BOUNDARY_RESOURCE = {"Fn::Sub": "arn:${AWS::Partition}:s3:::marathonphotodev-originals*/branding/*"}
API_RESOURCE = {
    "Fn::Join": [
        "",
        [{"Fn::ImportValue": "MarathonPhotoDev:Storage:v1:OriginalsBucketArn"}, "/branding/*"],
    ]
}
OPERATION = (
    "Event branding cleanup: the API may delete replaced and removed event logo and cover"
    " files under branding/* in the originals bucket"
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


def branding(resource: dict[str, Any], label: str) -> dict[str, Any]:
    found = [s for s in statements(resource) if s.get("Sid") == SID]
    require(len(found) == 1, label + "_branding_statement")
    return found[0]


def prepare(bases: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(bases)
    boundary = branding(out["SecurityFoundation"]["Resources"]["RuntimeBoundary"], "boundary")
    require(
        boundary.get("Effect") == "Allow"
        and boundary.get("Action") == BASE_ACTIONS
        and boundary.get("Resource") == BOUNDARY_RESOURCE,
        "boundary_branding_shape",
    )
    boundary["Action"] = list(BOUNDARY_ACTIONS)
    api = branding(out["Application"]["Resources"][API_POLICY], "api")
    require(
        api.get("Effect") == "Allow"
        and api.get("Action") == BASE_ACTIONS
        and api.get("Resource") == API_RESOURCE,
        "api_branding_shape",
    )
    api["Action"] = list(API_ACTIONS)
    return out


def verify(bases: dict[str, Any], outputs: dict[str, Any]) -> None:
    """Only the listed resources differ, each only in its BrandingObjects actions."""
    for name in STACKS:
        base, output = bases[name], outputs[name]
        require(set(base) == set(output), "sections:" + name)
        for section in base:
            if section != "Resources":
                require(base[section] == output[section], f"section_changed:{name}:{section}")
        require(set(base["Resources"]) == set(output["Resources"]), "resources_added:" + name)
        changed = {k for k in base["Resources"] if base["Resources"][k] != output["Resources"][k]}
        require(changed == DELTAS[name], "resources_changed:" + name)
        for key in changed:
            before = copy.deepcopy(base["Resources"][key])
            after = copy.deepcopy(output["Resources"][key])
            branding(after, "verify")["Action"] = BASE_ACTIONS
            require(before == after, f"statement_changed:{name}:{key}")


def load_bases() -> dict[str, Any]:
    manifest = json.loads((BASE / "release.json").read_bytes())
    bases = {}
    for name in STACKS:
        # Canonical form: a checkout may convert the committed file's line ending.
        document = json.loads((BASE / f"{name}.release.template.json").read_bytes())
        require(
            sha256(canonical(document)) == manifest["stacks"][name]["releaseSha256"],
            "base_hash_mismatch:" + name,
        )
        bases[name] = document
    return bases


def build() -> dict[str, bytes]:
    bases = load_bases()
    outputs = prepare(bases)
    verify(bases, outputs)
    files = {f"{name}.release.template.json": canonical(doc) for name, doc in outputs.items()}
    require(all(len(data) <= 51_200 for data in files.values()), "template_body_limit")
    release = copy.deepcopy(json.loads((BASE / "release.json").read_bytes()))
    release["operation"] = OPERATION
    for name in STACKS:
        stack = release["stacks"][name]
        # A stack still on P6-010's own base (HostedRuntime before the fotosho.co switch,
        # p6-010/domain_deploy.py) is also an accepted starting point; this release does not
        # change HostedRuntime, so it stays as it is.
        earlier = [stack["baseSha256"]] if stack["baseSha256"] != stack["releaseSha256"] else []
        stack["baseSha256"] = stack["releaseSha256"]
        stack["supersededSha256"] = earlier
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
    if args.check:
        outdated = stale()
        print(json.dumps({"releaseTemplatesCurrent": not outdated, "stale": outdated}))
        return 1 if outdated else 0
    OUT.mkdir(exist_ok=True)
    files = build()
    for name, data in files.items():
        (OUT / name).write_bytes(data)
    print(json.dumps({n: sha256(d) for n, d in files.items()}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
