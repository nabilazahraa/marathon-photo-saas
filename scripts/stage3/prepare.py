"""Export a combined source candidate without merging branches or changing the index."""

import argparse
import hashlib
import io
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELEASE = "3e4a99439c325b29f02a1e95532b53c2e69937be"
MAIN = "406fc78292f6d92500c3cfee6622ef241bf1236c"


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / ".storage"):
        raise SystemExit("output_must_be_in_workspace_storage")
    if out.exists():
        raise SystemExit("output_exists_preserve_previous_evidence")
    base = git("merge-base", RELEASE, MAIN).decode().strip()

    def changes(ref: str) -> set[str]:
        return set(git("diff", "--name-only", "-z", base, ref).decode().strip("\0").split("\0"))

    release_changes, main_changes = changes(RELEASE), changes(MAIN)
    if release_changes & main_changes:
        raise SystemExit("overlap_requires_explicit_file_review")
    out.mkdir(parents=True)
    source = out / "source"
    source.mkdir()
    # Git archive reads committed blobs only; it does not checkout/merge a branch.
    with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", RELEASE))) as archive:
        for item in archive.infolist():
            target = (source / item.filename).resolve()
            if not target.is_relative_to(source):
                raise SystemExit("unsafe_archive_path")
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(item))
    for name in sorted(main_changes):
        target = source / name
        # The inspected integration adds/modifies files only. Never infer a deletion.
        data = git("show", MAIN + ":" + name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    local_fix = "scripts/stage2/release.py"
    local_data = (ROOT / local_fix).read_bytes().replace(b"\r\n", b"\n")
    released_data = git("show", RELEASE + ":" + local_fix)
    fixes = {}
    if local_data != released_data:
        # Preserve the existing local scalar-audit fix as a separately identified delta.
        # This manifest is evidence only; it grants no source or deployment approval.
        (source / local_fix).write_bytes(local_data)
        fixes[local_fix] = hashlib.sha256(local_data).hexdigest()
    files = {
        p.relative_to(source).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(source.rglob("*"))
        if p.is_file()
    }
    manifest = {
        "state": "LOCAL_EXPORTED_CANDIDATE_NOT_A_COMMIT_OR_APPROVAL",
        "base": base,
        "deployed_frontend_head": RELEASE,
        "integrated_main": MAIN,
        "stage2_preserved_paths": sorted(release_changes),
        "main_overlay_paths": sorted(main_changes),
        "overlapping_paths": [],
        "existing_local_fix_sha256": fixes,
        "files_sha256": files,
        "aws_mutations": False,
        "git_merge_commit_push": False,
    }
    path = out / "source-manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "source_prepared": True,
                "stage2_paths_preserved": len(release_changes),
                "main_paths_integrated": len(main_changes),
                "conflicts": 0,
                "manifest_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "directory": str(out),
            }
        )
    )


if __name__ == "__main__":
    main()
