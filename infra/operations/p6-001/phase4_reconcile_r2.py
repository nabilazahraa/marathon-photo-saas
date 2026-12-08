"""One authenticated continuation of R1 failure; preserve both existing journals."""

import argparse
import copy
import hmac
import json
import subprocess
from pathlib import Path

import phase4_reconcile as r1
from phase4_contract import (
    DIRECTORY,
    ROOT,
    approval,
    canonical,
    require,
    safe_main,
    session,
    sha,
    verify_package,
)

OLD_HEAD = "b83f22cd52a95929108ae53c82128366b6a1893f"
OLD_HASH = "bfcd8a9a3e47c17d89ef2474887ed382586f2c225f683c7ca57e6d097fa50fdf"
OLD_JOURNAL = "70b98d72f0bb01221998b95dfced4b6293ed60b6500bdc49ac75a0f32f5162f0"
OLD_APPROVAL = {
    "reference": "P6-001-PHASE4-20261208-R1",
    "gate": "production_aws",
    "approvedBy": "Shaheer Tariq",
    "manifestSha256": OLD_HASH,
    "approvedHead": OLD_HEAD,
}
NEW_STATE = "phase4-execution-state-r2.json"
AMENDMENT = {
    "revision": 2,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "previousApprovalReference": OLD_APPROVAL["reference"],
    "stateFilename": NEW_STATE,
    "purpose": "Sanitized prerequisites diagnostics; preserve both failed attempts",
}
CHANGED = {
    "phase4_contract.py",
    "phase4_deploy.py",
    "phase4_otp.py",
    "phase4_reconcile.py",
    "amend_phase4.py",
}
ADDED = {"phase4_diagnostics.py", "phase4_reconcile_r2.py", "test_phase4_prerequisites_r2.py"}
PREFIX = "infra/operations/p6-001/"


def previous_manifest():
    merged = subprocess.run(
        ["git", "merge-base", "--is-ancestor", OLD_HEAD, "origin/main"],
        cwd=ROOT,
        capture_output=True,
    )
    require(merged.returncode == 0, "previous_human_merge_required")

    def blob(relative):
        result = subprocess.run(
            ["git", "show", OLD_HEAD + ":" + relative], cwd=ROOT, capture_output=True
        )
        require(result.returncode == 0, "previous_history_required")
        return result.stdout

    raw = blob(r1.MANIFEST_PATH)
    require(sha(raw) == OLD_HASH, "previous_manifest_binding")
    manifest = json.loads(raw)
    for relative, expected in manifest["filesSha256"].items():
        require(sha(blob(relative)) == expected, "previous_package_binding")
    return manifest


def verify_revision(manifest):
    if "amendmentR3" in manifest:
        from phase4_reconcile_r3 import verify_revision as verify_r3

        return verify_r3(manifest)
    old = previous_manifest()
    require(manifest.get("amendmentR2") == AMENDMENT, "r2_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR2"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {PREFIX + n for n in ADDED},
        "r2_file_scope",
    )
    for relative, expected in old["filesSha256"].items():
        if relative not in {PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][relative] == expected, "unaffected_package_changed")
    return old


def freeze():
    manifest = previous_manifest()
    files = set(manifest["filesSha256"]) | {PREFIX + n for n in ADDED}
    actual = {
        p.relative_to(ROOT).as_posix()
        for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
        if p.name != "operation.json"
    }
    require(files == actual, "r2_file_scope")
    for relative in files:
        digest = sha((ROOT / relative).read_bytes())
        if relative not in {PREFIX + n for n in CHANGED | ADDED}:
            require(digest == manifest["filesSha256"][relative], "unaffected_package_changed")
        manifest["filesSha256"][relative] = digest
    manifest["amendmentR2"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def authenticate_previous(raw, original, password):
    require(sha(raw) == OLD_JOURNAL, "r1_journal_changed")
    wrapper = json.loads(raw)
    require(set(wrapper) == {"state", "mac"}, "r1_journal_fields")
    state = wrapper["state"]
    require(
        set(state) == {"manifest", "completed", "attempting", "reconciliation"}
        and state["manifest"] == OLD_HASH
        and state["completed"] == []
        and state["attempting"] == "prerequisites",
        "only_observed_r1_failure_recoverable",
    )
    require(
        hmac.compare_digest(
            hmac.digest(r1.journal_key(password, OLD_HASH), canonical(state), "sha256").hex(),
            wrapper["mac"],
        ),
        "r1_journal_authentication",
    )
    first = r1.authenticate_failure(original, password)
    require(state["reconciliation"]["originalJournal"] == first, "original_history_changed")
    r1.require_reconciled(
        {"amendment": r1.AMENDMENT}, ROOT / "infra/.tools" / r1.NEW_STATE, state, OLD_APPROVAL
    )
    return wrapper


def require_reconciled(manifest, path, state, record):
    if "amendmentR2" not in manifest:
        return r1.require_reconciled(manifest, path, state, record)
    require(path.resolve() == (ROOT / "infra/.tools" / NEW_STATE).resolve(), "r2_state_path")
    history = state.get("reconciliationR2", {})
    previous = history.get("previousJournal")
    require(
        history.get("previousJournalSha256") == OLD_JOURNAL
        and history.get("previousManifestSha256") == OLD_HASH
        and history.get("approvedHead") == record["approvedHead"]
        and history.get("approvalReference") == record["reference"]
        and record["reference"] not in {r1.OLD_REFERENCE, OLD_APPROVAL["reference"]}
        and history.get("readOnlyPreflightsPassed") is True
        and isinstance(previous, dict)
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL,
        "approved_r2_reconciliation_required",
    )
    require(
        state.get("reconciliation") == previous["state"]["reconciliation"], "r1_history_changed"
    )


def reconcile(source, original, target, password, digest, record, check):
    require(
        source.resolve() == (ROOT / "infra/.tools" / r1.NEW_STATE).resolve()
        and original.resolve() == (ROOT / "infra/.tools/phase4-execution-state.json").resolve()
        and target.resolve() == (ROOT / "infra/.tools" / NEW_STATE).resolve(),
        "r2_journal_paths",
    )
    require(not target.exists(), "r2_reconciliation_already_exists")
    raw, first = source.read_bytes(), original.read_bytes()
    wrapper = authenticate_previous(raw, first, password)
    require(
        record["reference"] not in {r1.OLD_REFERENCE, OLD_APPROVAL["reference"]},
        "r2_approval_required",
    )
    check()
    require(
        source.read_bytes() == raw and original.read_bytes() == first,
        "journals_changed_during_preflight",
    )
    state = copy.deepcopy(wrapper["state"])
    state["manifest"] = digest
    state.pop("attempting")
    state["reconciliationR2"] = {
        "previousJournal": wrapper,
        "previousJournalSha256": OLD_JOURNAL,
        "previousManifestSha256": OLD_HASH,
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "readOnlyPreflightsPassed": True,
    }
    output = {
        "state": state,
        "mac": hmac.digest(r1.journal_key(password, digest), canonical(state), "sha256").hex(),
    }
    with target.open("xb") as stream:
        stream.write(canonical(output) + b"\n")
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--old-approval", type=Path)
    parser.add_argument("--profile", default="marathon-dev")
    parser.add_argument("--prepare-journal", action="store_true")
    args = parser.parse_args()
    path = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(path)
    verify_revision(manifest)
    if not args.prepare_journal:
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(
        args.approval is not None and args.old_approval is not None,
        "both_approval_records_required",
    )
    manifest, digest, record = approval(path, args.approval)
    require(json.loads(args.old_approval.read_bytes()) == OLD_APPROVAL, "r1_approval_binding")
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    reconcile(
        ROOT / "infra/.tools" / r1.NEW_STATE,
        ROOT / "infra/.tools/phase4-execution-state.json",
        ROOT / "infra/.tools" / NEW_STATE,
        password,
        digest,
        record,
        lambda: r1.live_preflights(read, config, manifest),
    )
    print(
        json.dumps(
            {
                "reconciled": True,
                "bothOriginalsPreserved": True,
                "awsMutations": 0,
                "manifestSha256": digest,
                "stateFilename": NEW_STATE,
            }
        )
    )


if __name__ == "__main__":
    safe_main(main)
