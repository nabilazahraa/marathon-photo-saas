"""Seal the P5-007 API image in CI. No AWS calls, no credentials.

Reuses the reviewed Phase 4 OCI validator (infra/operations/p6-001/seal_phase4_artifacts.py)
bound to this release's source commit and source archive (release/release.json), so the
attended publish step can check the exact bytes it uploads against this manifest.

    download_artifacts.py api --archive api.oci.tar --source-archive src.tar --output m.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "p6-001"))

import seal_phase4_artifacts as oci  # noqa: E402


def source() -> dict[str, str]:
    result: dict[str, str] = json.loads((HERE / "release" / "release.json").read_bytes())["source"]
    return result


def seal_api(archive: Path, source_archive: Path) -> dict[str, Any]:
    """The Phase 4 OCI checks, bound to this release's commit and its source archive."""
    pins = source()
    oci.SOURCE_SHA = pins["commit"]
    oci.SOURCE_ARCHIVE_SHA256 = pins["sourceArchiveSha256"]
    result: dict[str, Any] = oci.seal_api(archive, source_archive)
    result["schema"] = "marathon-photo/p5-007-api-artifact/v1"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["api"])
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--source-archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sealed = seal_api(args.archive, args.source_archive)
    args.output.write_text(json.dumps(sealed, indent=1, sort_keys=True) + "\n")
    print(json.dumps(sealed, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
