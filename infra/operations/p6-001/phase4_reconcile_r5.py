"""Pin the read-only verified CloudFormation policy-version transition; no IAM repair."""

import json
import subprocess
from datetime import UTC, datetime

import phase4_reconcile_r4 as r4
from phase4_contract import DIRECTORY, ROOT, canonical, require, sha

OLD_HEAD = "e1268ec4ad3a372cb5b5ad4e463a3db91017b217"
OLD_HASH = "62457b2279f2a1ee8692f3ab2316576ff9da71246c8a6cf1366ceeb4f183d0cd"
OLD_APPROVAL_HASH = "7a8773600cb1c1081638cbbbb41a87edf58b4f16161a7b7fd480b9a2f6ed003c"
OLD_APPROVAL = {
    "reference": r4.REFERENCE,
    "approvedBy": "Shaheer Tariq",
    "approvedHead": OLD_HEAD,
    "manifestSha256": OLD_HASH,
    "gate": "production_aws",
}
REFERENCE = "P6-001-PHASE4-20261209-R5"
NEW_STATE = "phase4-execution-state-r5.json"
ARN = "arn:aws:iam::089296488629:policy/marathon-photo/dev/RuntimeBoundary"
CURRENT_HASH = "871421bc1e190b4d5ecf829caf4ce5bc468cbe1c9f6189f29ecc769c3f360281"
RETAINED_HASH = "51e93f86e4c88e294ff5f2e7c68c77b66f8d09280aab66eb8f0e841dddd14ea4"
AMENDMENT = {
    "revision": 5,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousApprovalSha256": OLD_APPROVAL_HASH,
    "stateFilename": NEW_STATE,
    "runtimeTransition": {
        "arn": ARN,
        "versions": ["v3", "v4"],
        "defaultVersion": "v4",
        "currentDocumentSha256": CURRENT_HASH,
        "retainedDocumentSha256": RETAINED_HASH,
        "v4CreatedUtc": "2026-12-08T17:03:30+00:00",
    },
}
CHANGED = {"amend_phase4.py", "phase4_reconcile_r4.py"}
ADDED = {"phase4_reconcile_r5.py", "test_phase4_versions_r5.py"}


def previous_manifest():
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", OLD_HEAD, "origin/main"],
        cwd=ROOT,
        capture_output=True,
    )
    require(result.returncode == 0, "previous_human_merge_required")

    def blob(name):
        result = subprocess.run(
            ["git", "show", OLD_HEAD + ":" + name], cwd=ROOT, capture_output=True
        )
        require(result.returncode == 0, "previous_history_required")
        return result.stdout

    raw = blob(r4.r1.MANIFEST_PATH)
    require(sha(raw) == OLD_HASH, "previous_manifest_binding")
    manifest = json.loads(raw)
    for name, digest in manifest["filesSha256"].items():
        require(sha(blob(name)) == digest, "previous_package_binding")
    return manifest


def verify_revision(manifest):
    old = previous_manifest()
    require(manifest.get("amendmentR5") == AMENDMENT, "r5_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR5"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {r4.PREFIX + n for n in ADDED},
        "r5_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {r4.PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    return old


def freeze():
    manifest = previous_manifest()
    names = set(manifest["filesSha256"]) | {r4.PREFIX + n for n in ADDED}
    actual = {
        p.relative_to(ROOT).as_posix()
        for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
        if p.name != "operation.json"
    }
    require(names == actual, "r5_file_scope")
    for name in names:
        manifest["filesSha256"][name] = sha((ROOT / name).read_bytes())
    manifest["amendmentR5"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def verify_runtime_transition(arn, meta, versions, retained, old_hash, current, candidate):
    require(
        arn == ARN
        and meta["DefaultVersionId"] == "v4"
        and len(versions) == 2
        and {v["VersionId"]: v["IsDefaultVersion"] for v in versions} == {"v3": False, "v4": True}
        and next(v["CreateDate"] for v in versions if v["VersionId"] == "v4")
        == datetime(2026, 12, 8, 17, 3, 30, tzinfo=UTC)
        and old_hash == RETAINED_HASH == sha(canonical(retained))
        and sha(canonical(current)) == CURRENT_HASH == sha(canonical(candidate)),
        "verified_runtime_transition_changed",
    )


def require_history(manifest, state):
    require(manifest.get("amendmentR5") == AMENDMENT, "r5_amendment_binding")
    require(
        state.get("reconciliationR5")
        == {
            "supersededApproval": OLD_APPROVAL,
            "supersededApprovalSha256": OLD_APPROVAL_HASH,
            "failedR4ContinuationAbsent": True,
        },
        "r5_approval_history_changed",
    )


def reconcile(tools, superseded_approval, password, digest, record, check):
    require(
        superseded_approval.resolve() == (tools / "phase4-approval-r4.json").resolve(),
        "superseded_approval_path",
    )
    raw = superseded_approval.read_bytes()
    require(
        sha(raw) == OLD_APPROVAL_HASH and json.loads(raw) == OLD_APPROVAL, "r4_approval_binding"
    )
    require(not (tools / r4.NEW_STATE).exists(), "unexpected_r4_continuation")

    def guarded():
        check()
        require(superseded_approval.read_bytes() == raw, "superseded_approval_changed")
        require(not (tools / r4.NEW_STATE).exists(), "unexpected_r4_continuation")

    return r4.reconcile(
        tools,
        password,
        digest,
        record,
        guarded,
        state_name=NEW_STATE,
        reference=REFERENCE,
        amendment_history={
            "supersededApproval": json.loads(raw),
            "supersededApprovalSha256": sha(raw),
            "failedR4ContinuationAbsent": True,
        },
    )
