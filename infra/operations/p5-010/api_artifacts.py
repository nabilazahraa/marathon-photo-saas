"""Seal and verify the P5-010 API image. No AWS calls, no credentials.

CI (.github/workflows/p5-010-release.yml) builds the API image from the main commit it runs on,
archives that commit with ``git archive`` and seals both with the reviewed Phase 4 OCI
validator (infra/operations/p6-001/seal_phase4_artifacts.py), bound to that commit:

    api_artifacts.py seal --archive api.oci.tar --source-archive application-source.tar \
        --source-sha SHA --output api-manifest.json

Before the attended publish, the operator checks the downloaded artifact against the commit
the provenance check named. ``verify`` reseals the bytes and requires the manifest to match,
and rebuilds ``git archive`` of that commit from the local clone and requires it to equal the
sealed source archive. That binds the source archive to the commit. The image itself is bound
to the commit by the provenance-checked CI run that built it and by its revision label (the
seal does not compare image contents with the source), as in P5-007 and P6-001:

    api_artifacts.py verify --artifacts DIR --source-sha SHA
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(1, str(HERE.parent / "p6-001"))

import seal_phase4_artifacts as oci  # noqa: E402

SCHEMA = "marathon-photo/p5-010-api-artifact/v1"
ARCHIVE = "api.oci.tar"
SOURCE_ARCHIVE = "application-source.tar"
MANIFEST = "api-manifest.json"


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def seal(archive: Path, source_archive: Path, source_sha: str) -> dict[str, Any]:
    """The Phase 4 OCI checks, bound to this commit and the archive of that commit."""
    require(re.fullmatch(r"[0-9a-f]{40}", source_sha), "source_sha")
    oci.SOURCE_SHA = source_sha
    oci.SOURCE_ARCHIVE_SHA256 = oci.file_sha256(source_archive)
    result: dict[str, Any] = oci.seal_api(archive, source_archive)
    result["schema"] = SCHEMA
    return result


def local_source_archive_sha256(source_sha: str) -> str:
    """sha256 of ``git archive`` of the commit, from the local repository (as CI makes it)."""
    require(re.fullmatch(r"[0-9a-f]{40}", source_sha), "source_sha")
    process = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "archive", "--format=tar", source_sha],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    require(process.returncode == 0, "source_commit_unavailable_fetch_origin")
    return hashlib.sha256(process.stdout).hexdigest()


def verify(artifacts: Path, source_sha: str) -> dict[str, Any]:
    manifest = json.loads((artifacts / MANIFEST).read_bytes())
    require(isinstance(manifest, dict) and manifest.get("schema") == SCHEMA, "api_manifest_schema")
    require(manifest.get("sourceSha") == source_sha, "api_source_sha")
    require(
        manifest.get("sourceArchiveSha256") == local_source_archive_sha256(source_sha),
        "api_source_archive_binding",
    )
    sealed = seal(artifacts / ARCHIVE, artifacts / SOURCE_ARCHIVE, source_sha)
    require(sealed == manifest, "api_manifest_binding")
    return sealed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sealing = sub.add_parser("seal")
    sealing.add_argument("--archive", type=Path, required=True)
    sealing.add_argument("--source-archive", type=Path, required=True)
    sealing.add_argument("--source-sha", required=True)
    sealing.add_argument("--output", type=Path, required=True)
    checking = sub.add_parser("verify")
    checking.add_argument("--artifacts", type=Path, required=True)
    checking.add_argument("--source-sha", required=True)
    args = parser.parse_args()
    if args.action == "seal":
        sealed = seal(args.archive, args.source_archive, args.source_sha)
        args.output.write_text(json.dumps(sealed, indent=1, sort_keys=True) + "\n")
    else:
        sealed = verify(args.artifacts, args.source_sha)
    print(json.dumps(sealed, indent=1, sort_keys=True))
    return 0


def safe_main() -> None:
    """Print only a fixed label on failure, never a traceback or values."""
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException as error:
        text = str(error)
        label = (
            text
            if isinstance(error, ValueError) and re.fullmatch(r"[a-z0-9_]+", text)
            else type(error).__name__
        )
        print(json.dumps({"completed": False, "label": label}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    safe_main()
