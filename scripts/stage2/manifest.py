"""Seal/verify literal workspace bytes. This tool never invokes AWS."""

import argparse
import hashlib
import json
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / ".storage/stage2-gen3-20261205"


def safe(path, root=ROOT):
    current = path
    while current != root:
        if current == current.parent or not current.is_relative_to(root):
            raise ValueError("path_outside_workspace")
        if (
            current.is_symlink()
            or getattr(current.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("reparse_or_symlink_rejected")
        current = current.parent
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("resolved_path_outside_workspace")


def verify(manifest, expected):
    safe(manifest)
    if not expected or hashlib.sha256(manifest.read_bytes()).hexdigest() != expected:
        raise ValueError("approved_manifest_hash_mismatch")
    data = json.loads(manifest.read_bytes())
    if (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        != data["base_head"]
    ):
        raise ValueError("base_head_mismatch")
    names = set()
    for entry in data["files"]:
        rel = Path(entry["path"])
        if rel.is_absolute() or ".." in rel.parts or entry["path"] in names:
            raise ValueError("manifest_path_rejected")
        names.add(entry["path"])
        path = ROOT / rel
        safe(path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError("source_file_changed")
    export = RELEASE / "candidate-web-source"
    actual = set()
    for path in export.rglob("*"):
        safe(path)
        if path.is_file():
            if path.name.startswith(".env") or any(
                x in path.relative_to(export).parts
                for x in (".aws", ".storage", "node_modules", ".next", ".amplify")
            ):
                raise ValueError("forbidden_source_export")
            actual.add(path.relative_to(ROOT).as_posix())
    expected_export = {x for x in names if x.startswith(export.relative_to(ROOT).as_posix() + "/")}
    if not actual or actual != expected_export:
        raise ValueError("source_inventory_changed")
    return data


def seal():
    previous = json.loads((RELEASE / "source-manifest.json").read_bytes())
    paths = {e["path"] for e in previous["files"]}
    for directory in (
        ROOT / "scripts/stage2",
        RELEASE / "policies",
        RELEASE / "candidate-web-source",
    ):
        for p in directory.rglob("*"):
            safe(p)
            if p.is_file() and "__pycache__" not in p.parts:
                paths.add(p.relative_to(ROOT).as_posix())
    paths.update(
        [
            "infra/lib/gen3-provisioning.ts",
            "infra/bin/gen3-policies.ts",
            "infra/test/gen3-provisioning.test.ts",
            ".github/workflows/stage2-frontend.yml",
            "tasks/P3-STAGE2-APPROVAL-1.yaml",
            "tasks/P3-STAGE2-APPROVAL-2.yaml",
            ".storage/stage2-gen3-20261205/basic-plan-evidence-20261205.json",
            ".storage/stage2-gen3-20261205/approval-2-commands.ps1.txt",
            ".storage/stage2-gen3-20261205/approval-2-publish-paths.json",
            ".storage/stage2-gen3-20261205/bindings.private.json",
            ".storage/stage2-gen3-20261205/preflight-20261205T112447548828Z/checks.json",
            ".storage/stage2-gen3-20261205/preflight-20261205T112447548828Z/bindings-evidence.private.json",
        ]
    )
    for p in (RELEASE / "approval-1-evidence").rglob("*"):
        safe(p)
        if p.is_file():
            paths.add(p.relative_to(ROOT).as_posix())
    for directory in (RELEASE / "cdk.out", RELEASE / "prepared"):
        if directory.exists():
            for p in directory.rglob("*.json"):
                safe(p)
                if p.is_file():
                    paths.add(p.relative_to(ROOT).as_posix())
    content = {
        "base_head": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "status": "candidate_for_independent_review_and_owner_approval",
        "previous_approved_manifest_sha256": (
            "8824751b958c320f881e6f0377873e5b8e93d825f100bcf89891027b057409da"
        ),
        "files": [
            {"path": p, "sha256": hashlib.sha256((ROOT / p).read_bytes()).hexdigest()}
            for p in sorted(paths)
        ],
    }
    path = RELEASE / "release-manifest.json"
    path.write_bytes((json.dumps(content, indent=2, sort_keys=True) + "\n").encode())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (RELEASE / "release-manifest.sha256").write_bytes((digest + "\n").encode())
    verify(path, digest)
    print(digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seal", action="store_true")
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--approved-sha256")
    args = parser.parse_args()
    if args.seal:
        seal()
    elif args.verify:
        verify(args.verify.resolve(), args.approved_sha256)
        print("exact_source_manifest_verified")
    else:
        parser.error("Choose --seal or --verify")
