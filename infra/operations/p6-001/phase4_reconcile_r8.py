"""Only reviewed CloudTrail diagnostics and preserved R7 approval bindings."""

import json
import subprocess

import phase4_reconcile_r7 as r7
from phase4_contract import DIRECTORY, ROOT, require, sha

OLD_HEAD = "2e331fd7b9fac7c0e0802a27ae3d281dac286159"
OLD_HASH = "2bf490297f2e6caaf94af391c16105d165c578028e890265bbd4b8d5eee76588"
OLD_APPROVAL_HASH = "dd8dbf95725aaac869cb87907da451c29e93f6d02150730f30461767a6dfec6d"
OLD_APPROVAL = dict(
    reference=r7.REFERENCE,
    approvedBy="Shaheer Tariq",
    approvedHead=OLD_HEAD,
    manifestSha256=OLD_HASH,
    gate="production_aws",
)
REFERENCE = "P6-001-PHASE4-20261209-R8"
NEW_STATE = "phase4-execution-state-r8.json"
AMENDMENT = {
    "revision": 8,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousApprovalSha256": OLD_APPROVAL_HASH,
    "stateFilename": NEW_STATE,
    "diagnosticMethod": {"cloudtrail": ["lookup_events"]},
}
HISTORY = {
    "previousApproval": OLD_APPROVAL,
    "previousApprovalSha256": OLD_APPROVAL_HASH,
    "failedR7ContinuationAbsent": True,
}
CHANGED = {"amend_phase4.py", "phase4_diagnostics.py", "phase4_reconcile_r7.py"}
ADDED = {"phase4_reconcile_r8.py", "test_phase4_cloudtrail_r8.py"}


def blob(name):
    result = subprocess.run(["git", "show", OLD_HEAD + ":" + name], cwd=ROOT, capture_output=True)
    require(result.returncode == 0, "previous_history_required")
    return result.stdout


def previous_manifest():
    require(
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", OLD_HEAD, "origin/main"],
            cwd=ROOT,
            capture_output=True,
        ).returncode
        == 0,
        "previous_human_merge_required",
    )
    raw = blob(r7.r6.r4.r1.MANIFEST_PATH)
    require(sha(raw) == OLD_HASH, "previous_manifest_binding")
    manifest = json.loads(raw)
    for name, digest in manifest["filesSha256"].items():
        require(sha(blob(name)) == digest, "previous_package_binding")
    return manifest


def verify_revision(manifest):
    old = previous_manifest()
    require(manifest.get("amendmentR8") == AMENDMENT, "r8_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR8"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"])
        == set(old["filesSha256"]) | {r7.r6.r4.PREFIX + n for n in ADDED},
        "r8_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {r7.r6.r4.PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    name = r7.r6.r4.PREFIX + "phase4_diagnostics.py"
    require(
        (ROOT / name).read_bytes()
        == blob(name).replace(
            b"METHODS = {", b'METHODS = {\n    "cloudtrail": {"lookup_events"},', 1
        ),
        "only_cloudtrail_lookup_allowed",
    )
    return old


def freeze():
    manifest = previous_manifest()
    names = set(manifest["filesSha256"]) | {r7.r6.r4.PREFIX + n for n in ADDED}
    require(
        names
        == {
            p.relative_to(ROOT).as_posix()
            for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
            if p.name != "operation.json"
        },
        "r8_file_scope",
    )
    manifest["filesSha256"] = {n: sha((ROOT / n).read_bytes()) for n in names}
    manifest["amendmentR8"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def require_history(manifest, state):
    require(
        manifest.get("amendmentR8") == AMENDMENT and state.get("reconciliationR8") == HISTORY,
        "r8_approval_history_changed",
    )


def reconcile(tools, password, digest, record, check):
    approval = tools / "phase4-approval-r7.json"
    raw = approval.read_bytes()
    require(
        sha(raw) == OLD_APPROVAL_HASH and json.loads(raw) == OLD_APPROVAL, "r7_approval_binding"
    )
    require(not (tools / r7.NEW_STATE).exists(), "unexpected_r7_continuation")

    def guarded(state):
        check(state)
        require(
            approval.read_bytes() == raw and not (tools / r7.NEW_STATE).exists(),
            "r7_history_changed_during_preflight",
        )

    return r7.reconcile(
        tools,
        password,
        digest,
        record,
        guarded,
        state_name=NEW_STATE,
        reference=REFERENCE,
        amendment_history=HISTORY,
    )
