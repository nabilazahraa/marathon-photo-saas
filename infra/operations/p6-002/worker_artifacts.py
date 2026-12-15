"""P6-002 worker package: seal the CI build, and verify it before the pipeline deploys it.

The `worker` job of .github/workflows/deploy.yml builds the locked Lambda package twice from
the run's commit with scripts/package_worker.py (no AWS credentials), requires identical
bytes, imports it in the Lambda ARM64 runtime, then seals it here. The `deploy` job verifies
the downloaded ZIP against that seal for the commit it deploys. The package key is the ZIP's
SHA-256 under ``p6-002-worker/`` in the CDK assets bucket (``p6-002-worker/<sha256>.zip``).

    python worker_artifacts.py seal --archive worker.zip --source-sha SHA \
        --output DIR/worker-manifest.json

No AWS calls.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

SCHEMA = "marathon-photo/p6-002-worker-artifact/v1"
ARCHIVE = "worker.zip"
MANIFEST = "worker-manifest.json"
# The Lambda deployment package limit for a ZIP uploaded through S3 (unzipped 250 MiB is
# checked by package_worker.py).
MAX_BYTES = 250 * 1024 * 1024
# Worker packages live under their own prefix, the only one the deploy role may write in the
# shared CDK assets bucket (CDK asset keys have none), so it cannot plant another stack's asset.
PREFIX = "p6-002-worker/"
KEY = re.compile(r"p6-002-worker/[0-9a-f]{64}\.zip")


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def digest(path: Path) -> bytes:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            value.update(chunk)
    return value.digest()


def seal(archive: Path, source_sha: str) -> dict[str, Any]:
    require(re.fullmatch(r"[0-9a-f]{40}", source_sha), "worker_source_sha")
    require(archive.is_file() and not archive.is_symlink(), "worker_archive")
    size = archive.stat().st_size
    require(0 < size <= MAX_BYTES, "worker_archive_size")
    with zipfile.ZipFile(archive) as package:
        names = set(package.namelist())
        require(package.testzip() is None, "worker_archive_corrupt")
    # The Lambda handler and the worker code must be in the package.
    require(
        {"index.py", "marathon_api/worker/lambda_handler.py"} <= names, "worker_archive_entries"
    )
    raw = digest(archive)
    return {
        "schema": SCHEMA,
        "sourceSha": source_sha,
        "zipSha256": raw.hex(),
        # Lambda reports CodeSha256 as base64 of the same digest (readback after the update).
        "codeSha256": base64.b64encode(raw).decode(),
        "packageKey": PREFIX + raw.hex() + ".zip",
        "bytes": size,
    }


def verify(artifacts: Path, source_sha: str) -> dict[str, Any]:
    """Reseal the downloaded ZIP; it must equal the manifest the worker job wrote, for the
    commit this run deploys."""
    manifest = json.loads((artifacts / MANIFEST).read_bytes())
    require(isinstance(manifest, dict) and manifest.get("schema") == SCHEMA, "worker_manifest")
    require(manifest.get("sourceSha") == source_sha, "worker_source_binding")
    sealed = seal(artifacts / ARCHIVE, source_sha)
    require(manifest == sealed, "worker_manifest_binding")
    require(KEY.fullmatch(sealed["packageKey"]), "worker_package_key")
    return sealed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sealing = sub.add_parser("seal")
    sealing.add_argument("--archive", type=Path, required=True)
    sealing.add_argument("--source-sha", required=True)
    sealing.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sealed = seal(args.archive, args.source_sha)
    require(not args.output.exists(), "worker_manifest_exists")
    args.output.write_text(json.dumps(sealed, indent=1, sort_keys=True) + "\n", "utf-8")
    print(json.dumps(sealed, sort_keys=True))


def safe_main() -> None:
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:  # noqa: BLE001
        text = str(error)
        label = text if isinstance(error, ValueError) and re.fullmatch(r"[a-z_]+", text) else ""
        print(json.dumps({"sealed": False, "label": label or type(error).__name__}))
        sys.exit(1)


if __name__ == "__main__":
    safe_main()
