"""Seal combined-release build artifacts in CI. No AWS calls, no credentials.

Reuses the Phase 4 OCI and frontend validators with the release commit, so the attended
publish step can check the exact bytes it uploads against these manifests.

    release_artifacts.py api --archive api.oci.tar --source-archive src.tar --output m.json
    release_artifacts.py worker --archive worker.zip --output m.json
    release_artifacts.py frontend --archive frontend-build.tar --output m.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import seal_phase4_artifacts as oci

RELEASE = "28a392117776ff6a83c3d9caaa7ff0c12abb0658"
# git archive --format=tar of RELEASE (core.autocrlf=false); deterministic for a commit.
SOURCE_ARCHIVE_SHA256 = "0f4009f6a82225578086566de40a687e1086cada9b76a432958a682e90105679"


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def file_sha256(path: Path) -> str:
    return oci.file_sha256(path)


def seal_api(archive: Path, source_archive: Path) -> dict[str, object]:
    """The Phase 4 OCI checks, bound to the release commit and its source archive."""
    oci.SOURCE_SHA = RELEASE
    oci.SOURCE_ARCHIVE_SHA256 = SOURCE_ARCHIVE_SHA256
    result = oci.seal_api(archive, source_archive)
    result["schema"] = "marathon-photo/release-api-artifact/v1"
    return result


def seal_worker(archive: Path) -> dict[str, object]:
    with zipfile.ZipFile(archive) as handle:
        names = handle.namelist()
        require(len(names) == len(set(names)), "worker_duplicate_members")
        require("index.py" in names, "worker_entrypoint")
        require(
            "marathon_api/worker/face_indexing.py" in names
            and "marathon_api/worker/face_retention.py" in names,
            "worker_face_code_required",
        )
        require(
            not any(n.startswith(("/", "..")) or "/../" in n or n.endswith(".env") for n in names),
            "worker_archive_path",
        )
    digest = file_sha256(archive)
    return {
        "schema": "marathon-photo/release-worker-artifact/v1",
        "sourceSha": RELEASE,
        "zipSha256": digest,
        # CDK asset naming: the publish step stores it under this key.
        "packageKey": digest + ".zip",
        "publishedToAws": False,
    }


def seal_frontend(archive: Path) -> dict[str, object]:
    from phase4_publish import frontend_zip

    digest = file_sha256(archive)
    body = frontend_zip(archive, digest)
    return {
        "schema": "marathon-photo/release-frontend-artifact/v1",
        "sourceSha": RELEASE,
        "archiveSha256": digest,
        "deploymentZipSha256": hashlib.sha256(body).hexdigest(),
        "privateRuntimeSettingsIncluded": False,
        "publishedToAws": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["api", "worker", "frontend"])
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--source-archive", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.kind == "api":
        require(args.source_archive is not None, "source_archive_required")
        result = seal_api(args.archive, args.source_archive)
    elif args.kind == "worker":
        result = seal_worker(args.archive)
    else:
        result = seal_frontend(args.archive)
    args.output.write_bytes((json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
