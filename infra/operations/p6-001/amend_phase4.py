"""Freeze only the reviewed R1 launcher delta against PR94; offline, no rebuild."""

import json

from phase4_contract import DIRECTORY, ROOT, require, safe_main, sha
from phase4_reconcile import (
    ADDED_FILES,
    AMENDMENT,
    CHANGED_FILES,
    original_manifest,
    verify_amendment,
)


def main():
    manifest = original_manifest()
    files = set(manifest["filesSha256"]) | ADDED_FILES
    actual = {
        p.relative_to(ROOT).as_posix()
        for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
        if p.name != "operation.json"
    }
    require(files == actual, "amendment_file_scope")
    for relative in files:
        digest = sha((ROOT / relative).read_bytes())
        if relative not in CHANGED_FILES | ADDED_FILES:
            require(digest == manifest["filesSha256"][relative], "unaffected_package_changed")
        manifest["filesSha256"][relative] = digest
    manifest["amendment"] = AMENDMENT
    verify_amendment(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(
        json.dumps(
            {"manifestSha256": sha(raw), "awsCalls": 0, "applicationArtifactsRebuilt": False}
        )
    )


if __name__ == "__main__":
    safe_main(main)
