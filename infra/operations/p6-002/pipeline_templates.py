"""P6-002 part 2: the HostedRuntime release template the migration pipeline needs.

Input: the P5-007 release templates the hosted development stack runs (hash-pinned by
the P5-007 release.json).
Output (release/): the same SecurityFoundation and Application templates, and HostedRuntime
with exactly one change: Phase4PreviousApiTaskArn, the task definition the service keeps
while the API is dormant, accepts any revision of the API family (AllowedPattern) instead of
only revision 5. The pipeline's dormant step sets it to the revision the service runs, so a
new image can be registered and migrated before the service moves. Nothing else changes, and
CloudFormation will not apply it alone (no resource changes): deploy.py sends it with the
next API image change.

Main's CDK synthesizes HostedRuntime to this output exactly (infra/test/p6-001-release.test.ts).
This module makes no AWS calls.

    python pipeline_templates.py          # rewrite release/
    python pipeline_templates.py --check  # fail if the committed outputs are stale
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "p5-007" / "release"
OUT = HERE / "release"
STACKS = ("SecurityFoundation", "Application", "HostedRuntime")
PARAMETER = "Phase4PreviousApiTaskArn"
OLD_DEFINITION = {
    "AllowedValues": [
        "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:5"
    ],
    "Type": "String",
}
NEW_DEFINITION = {
    "AllowedPattern": (
        "^arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:[0-9]{1,6}$"
    ),
    "Type": "String",
}
OPERATION = (
    "P6-002 part 2: Phase4PreviousApiTaskArn accepts any API revision for the pipeline's"
    " dormant step (no resource change)"
)


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def build() -> dict[str, bytes]:
    manifest = json.loads((BASE / "release.json").read_bytes())
    documents = {}
    for name in STACKS:
        document = json.loads((BASE / f"{name}.release.template.json").read_bytes())
        require(
            sha256(canonical(document)) == manifest["stacks"][name]["releaseSha256"],
            "base_hash_mismatch:" + name,
        )
        documents[name] = document
    runtime = copy.deepcopy(documents["HostedRuntime"])
    require(runtime["Parameters"][PARAMETER] == OLD_DEFINITION, "base_parameter")
    runtime["Parameters"][PARAMETER] = copy.deepcopy(NEW_DEFINITION)
    # Exactly one difference from the base.
    before = documents["HostedRuntime"]
    require(
        {k for k in set(before) | set(runtime) if before.get(k) != runtime.get(k)}
        == {"Parameters"},
        "only_parameters_change",
    )
    require(
        {
            k
            for k in set(before["Parameters"]) | set(runtime["Parameters"])
            if before["Parameters"].get(k) != runtime["Parameters"].get(k)
        }
        == {PARAMETER},
        "only_one_parameter_changes",
    )
    documents["HostedRuntime"] = runtime
    files = {f"{name}.release.template.json": canonical(doc) for name, doc in documents.items()}
    require(all(len(data) <= 51_200 for data in files.values()), "template_body_limit")
    out = copy.deepcopy(manifest)
    out["operation"] = OPERATION
    stack = out["stacks"]["HostedRuntime"]
    stack["baseSha256"] = stack["releaseSha256"]
    stack["releaseSha256"] = sha256(files["HostedRuntime.release.template.json"])
    files["release.json"] = canonical(out)
    return files


def stale() -> list[str]:
    files = build()
    return [n for n, d in files.items() if not (OUT / n).is_file() or (OUT / n).read_bytes() != d]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = build()
    outdated = stale()
    if args.check:
        print(json.dumps({"releaseTemplatesCurrent": not outdated, "stale": outdated}))
        return 1 if outdated else 0
    OUT.mkdir(exist_ok=True)
    for name, data in files.items():
        (OUT / name).write_bytes(data)
    print(json.dumps({n: sha256(d) for n, d in files.items()}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
