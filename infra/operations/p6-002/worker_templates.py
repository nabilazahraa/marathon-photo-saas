"""P6-002 worker deploys: the Processing release template with worker packages under a prefix.

Input: the P4-012 Processing release template the stack runs (hash-pinned below; applied
15 Dec 2026). Output (worker-release/): the same template with exactly one change:
WorkerPackageKey accepts only ``p6-002-worker/<sha256>.zip`` instead of ``<sha256>.zip``.

Why (security review of PR #183): the deploy role may write new objects to the shared CDK
assets bucket. Limited to the ``p6-002-worker/`` prefix, it cannot pre-plant an object under
a name a later CDK asset of another stack would use (CDK asset keys have no prefix).

Main's CDK synthesizes Processing to this output exactly (infra/test/p6-001-release.test.ts,
through worker.json). This module makes no AWS calls.

    python worker_templates.py          # rewrite worker-release/
    python worker_templates.py --check  # fail if the committed output is stale
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "p4-012" / "release" / "Processing.release.template.json"
BASE_SHA256 = "8576b6229ac04cac70c60975d749a219c43626b684a7959a9eebde469159e2d7"
OUT = HERE / "worker-release"
NAME = "Processing.release.template.json"
PARAMETER = "WorkerPackageKey"
PREFIX = "p6-002-worker/"
OLD_DEFINITION = {
    "AllowedPattern": "^[a-f0-9]{64}\\.zip$",
    "Description": "SHA-256-named worker package in the CDK assets bucket (main's worker).",
    "Type": "String",
}
NEW_DEFINITION = {
    "AllowedPattern": "^p6-002-worker/[a-f0-9]{64}\\.zip$",
    "Description": (
        "SHA-256-named worker package under p6-002-worker/ in the CDK assets bucket"
        " (main's worker)."
    ),
    "Type": "String",
}


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def build() -> bytes:
    base = json.loads(BASE.read_bytes())
    require(sha256(canonical(base)) == BASE_SHA256, "base_hash_mismatch")
    require(base["Parameters"][PARAMETER] == OLD_DEFINITION, "base_parameter")
    release = copy.deepcopy(base)
    release["Parameters"][PARAMETER] = copy.deepcopy(NEW_DEFINITION)
    changed = {k for k in set(base) | set(release) if base.get(k) != release.get(k)}
    require(changed == {"Parameters"}, "only_parameters_change")
    parameters = set(base["Parameters"]) | set(release["Parameters"])
    require(
        {k for k in parameters if base["Parameters"].get(k) != release["Parameters"].get(k)}
        == {PARAMETER},
        "only_one_parameter_changes",
    )
    data = canonical(release)
    require(len(data) <= 51_200, "template_body_limit")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = build()
    current = (OUT / NAME).is_file() and (OUT / NAME).read_bytes() == data
    if args.check:
        print(json.dumps({"workerTemplateCurrent": current}))
        return 0 if current else 1
    OUT.mkdir(exist_ok=True)
    (OUT / NAME).write_bytes(data)
    print(json.dumps({NAME: sha256(data)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
