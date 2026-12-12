"""P6-010 fotosho.co: the release templates. This module makes no AWS calls.

Input (hash-pinned): the P6-009 release templates, which the live stacks run. Each output is its
input plus only:

- HostedRuntime: the API task's MARATHON_ALLOWED_ORIGIN is the product's public web address,
  https://fotosho.co (owner decision, 13 December 2026), instead of the ParticipantWebOrigin
  parameter (the generated Gen3 address). The web server sends its MARATHON_WEB_ORIGIN as
  Origin and the API builds payment return links from this value, so both move together.
  ParticipantWebOrigin stays defined, so the pipeline's parameter set is unchanged; nothing
  reads it.
- SecurityFoundation and Application: unchanged.

No parameter, condition or other resource changes. Main's CDK synthesizes the HostedRuntime
output exactly (infra/test/p6-001-release.test.ts). The operator applies HostedRuntime with
domain_deploy.py when fotosho.co is live; later API change sets reuse it (P6-002 deploy.py).

    python domain_templates.py          # rewrite release/
    python domain_templates.py --check  # fail if the committed outputs are stale
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "p6-009" / "release"
OUT = HERE / "release"
STACKS = ("SecurityFoundation", "Application", "HostedRuntime")
PUBLIC_WEB_ORIGIN = "https://fotosho.co"
VARIABLE = "MARATHON_ALLOWED_ORIGIN"
PREVIOUS_VALUE = {"Ref": "ParticipantWebOrigin"}
DELTAS: dict[str, set[str]] = {
    "SecurityFoundation": set(),
    "Application": set(),
    "HostedRuntime": {"ApiTask"},
}
OPERATION = (
    "P6-010 fotosho.co: the API accepts the product's public web address,"
    " https://fotosho.co, as its allowed origin"
)


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def prepare(bases: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(bases)
    task = out["HostedRuntime"]["Resources"]["ApiTask"]["Properties"]
    environment = task["ContainerDefinitions"][0]["Environment"]
    found = [e for e in environment if isinstance(e, dict) and e.get("Name") == VARIABLE]
    require(len(found) == 1 and found[0]["Value"] == PREVIOUS_VALUE, "allowed_origin_shape")
    found[0]["Value"] = PUBLIC_WEB_ORIGIN
    parameter = out["HostedRuntime"]["Parameters"].get("ParticipantWebOrigin")
    require(parameter is not None, "participant_parameter_kept")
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
        stack["supersededSha256"] = []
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
