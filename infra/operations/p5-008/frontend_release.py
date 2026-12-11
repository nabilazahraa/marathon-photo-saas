"""P5-008 website release: seal the frontend build in CI, publish it in an attended step.

The p5-008-release workflow (manual run on main) builds the web app from the run's own commit
with no AWS credentials or private settings, and seals it here. The attended publish step
rechecks the downloaded bytes against that seal and the private record, then deploys them
to the existing Amplify Gen3 app with the reviewed P6-001 publisher
(infra/operations/p6-001/phase4_publish.py: prebuilt ZIP only, existing app and environment
only). Run publish only under the recorded production_aws decision for this release
(docs/runbooks/p5-008-download-buttons.md).

    python frontend_release.py seal --archive frontend-build.tar --source-sha SHA --output m.json
    python frontend_release.py verify --artifacts DIR --source-sha HEAD_SHA
    python frontend_release.py --record ../../.tools/p5-008-record.json publish --artifacts DIR
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "p6-001"))

ROOT = HERE.parents[2]
SCHEMA = "marathon-photo/p5-008-frontend-artifact/v1"
RECORD_FIELDS = {"reference", "sourceSha", "frontendArchiveSha256", "frontendZipSha256"}
ARCHIVE = "frontend-build.tar"
MANIFEST = "frontend-manifest.json"


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def seal(archive: Path, source_sha: str) -> dict[str, Any]:
    """The archive hash and the hash of the exact deployment ZIP the publisher will send."""
    from phase4_publish import frontend_zip

    require(re.fullmatch(r"[0-9a-f]{40}", source_sha), "source_sha")
    digest = file_sha256(archive)
    body = frontend_zip(archive, digest)
    return {
        "schema": SCHEMA,
        "sourceSha": source_sha,
        "archiveSha256": digest,
        "deploymentZipSha256": hashlib.sha256(body).hexdigest(),
        "privateRuntimeSettingsIncluded": False,
        "publishedToAws": False,
    }


def verify(artifacts: Path, source_sha: str) -> dict[str, Any]:
    """Reseal the downloaded archive; it must equal the manifest the workflow wrote, for the
    commit the provenance check proved (the run's head_sha)."""
    manifest = json.loads((artifacts / MANIFEST).read_bytes())
    require(isinstance(manifest, dict) and manifest.get("schema") == SCHEMA, "frontend_manifest")
    require(manifest.get("sourceSha") == source_sha, "frontend_source_sha")
    sealed = seal(artifacts / ARCHIVE, source_sha)
    require(manifest == sealed, "frontend_manifest_binding")
    return sealed


def load_record(path: Path) -> dict[str, str]:
    require(path.resolve().is_relative_to((ROOT / "infra/.tools").resolve()), "private_record_path")
    record = json.loads(path.read_bytes())
    require(isinstance(record, dict) and set(record) == RECORD_FIELDS, "record_fields")
    # P4-009 (roster editing) also ships its website with this tool
    # (docs/runbooks/p4-009-release.md).
    require(
        re.fullmatch(r"(P5-008|P4-009)-[A-Z0-9-]{8,100}", record["reference"]), "approval_reference"
    )
    require(re.fullmatch(r"[0-9a-f]{40}", record["sourceSha"]), "record_source_sha")
    for key in ("frontendArchiveSha256", "frontendZipSha256"):
        require(re.fullmatch(r"[0-9a-f]{64}", record[key]), "record_digest")
    return dict(record)


def publish(session: Any, artifacts: Path, record: dict[str, str]) -> dict[str, Any]:
    from phase4_publish import publish_frontend

    sealed = verify(artifacts, record["sourceSha"])
    require(
        sealed["archiveSha256"] == record["frontendArchiveSha256"]
        and sealed["deploymentZipSha256"] == record["frontendZipSha256"],
        "frontend_record_binding",
    )
    result: dict[str, Any] = publish_frontend(
        session,
        artifacts / ARCHIVE,
        record["frontendArchiveSha256"],
        record["frontendZipSha256"],
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    sealing = sub.add_parser("seal")
    sealing.add_argument("--archive", type=Path, required=True)
    sealing.add_argument("--source-sha", required=True)
    sealing.add_argument("--output", type=Path, required=True)
    checking = sub.add_parser("verify")
    checking.add_argument("--artifacts", type=Path, required=True)
    checking.add_argument("--source-sha", required=True)
    sub.add_parser("publish").add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "seal":
        result = seal(args.archive, args.source_sha)
        args.output.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    elif args.action == "verify":
        result = verify(args.artifacts, args.source_sha)
    else:
        require(args.record is not None, "record_required")
        record = load_record(args.record)
        from release_deploy import aws, require_fresh_credentials

        require_fresh_credentials(300)
        session, _ = aws()
        result = publish(session, args.artifacts, record)
    print(json.dumps(result, indent=1, sort_keys=True))


def safe_main() -> None:
    """Print only a fixed label, a reviewed operation label or an AWS error code."""
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:
        shown: dict[str, Any] = {"completed": False}
        report = getattr(error, "report", None)
        if callable(report):
            values = report()
            shown["label"] = "operation_failed"
            for key, pattern in (
                ("operation", r"[a-z0-9_.-]{1,80}"),
                ("errorCode", r"[A-Za-z0-9]{1,80}"),
                ("guard", r"[a-z0-9_]{1,100}"),
            ):
                value = values.get(key) if isinstance(values, dict) else None
                shown[key] = (
                    value if isinstance(value, str) and re.fullmatch(pattern, value) else None
                )
        else:
            text = str(error)
            shown["label"] = (
                text
                if isinstance(error, ValueError) and re.fullmatch(r"[a-z0-9_]+", text)
                else type(error).__name__
            )
        print(json.dumps(shown))
        raise SystemExit(1) from None


if __name__ == "__main__":
    safe_main()
