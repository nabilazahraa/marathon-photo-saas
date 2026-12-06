"""Offline exact-source overlay; preserve the prior exported candidate and evidence."""

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRIOR = ROOT / ".storage/stage3-20261206/candidate-406fc78"
OUT = ROOT / ".storage/stage3-20261206/operator-implementation/integrated-release"
PRIOR_SHA = "4598168707302a2b83c8f6338c76a4dfcf5aa25443074213c43a7f66e678c413"
OVERLAY = (
    "apps/api/Dockerfile",
    "scripts/stage3/migrate_0017.py",
    "scripts/stage3/private_migration_task.py",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if digest(PRIOR / "source-manifest.json") != PRIOR_SHA or OUT.exists():
        raise SystemExit("prior_source_changed_or_output_exists_preserve_evidence")
    prior = json.loads((PRIOR / "source-manifest.json").read_text("utf-8"))
    for name, expected in prior["files_sha256"].items():
        if digest(PRIOR / "source" / name) != expected:
            raise SystemExit("exported_source_changed")
    for name in OVERLAY:
        if not (ROOT / name).is_file():
            raise SystemExit("operator_source_incomplete")
    shutil.copytree(
        PRIOR / "source", OUT / "source", ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    for name in OVERLAY:
        target = OUT / "source" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    manifest = {
        "state": "PREPARED_NOT_COMMITTED_NOT_BUILT_NOT_APPROVED",
        "prior_manifest_sha256": PRIOR_SHA,
        "deployed_frontend_head": prior["deployed_frontend_head"],
        "integrated_main": prior["integrated_main"],
        "overlay_sha256": {name: digest(ROOT / name) for name in OVERLAY},
        "files_sha256": {
            path.relative_to(OUT / "source").as_posix(): digest(path)
            for path in sorted((OUT / "source").rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts
        },
        "frontend_deployment_required_for_main_delta": False,
        "remaining_release_gates": [
            "independent_operator_review_and_qa",
            "exact_integrated_commit_hosted_ci_and_nabila_approval",
            "artifact_publication_and_initializer_task_revision_approval",
            "restore_only_migration_rehearsal",
            "separate_live_migration_and_runtime_deployment_approval",
        ],
        "processing_enabled": False,
        "rds_restoration_deadline": "2026-12-11",
        "aws_mutations": False,
    }
    packet = OUT / "source-manifest.json"
    packet.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps({"integrated_source_prepared": True, "source_manifest_sha256": digest(packet)})
    )


if __name__ == "__main__":
    main()
