"""R11: compare the R10 operator trust without regard to principal order; never rewrite it.

R10 wrote the approved trust (nabila-admin added, shaheer-admin kept) exactly once. IAM
returns that document's two principals in either order from one read to the next, so
R10's byte-exact readback refused, and its STS probe had first run before the change
propagated. The live trust means exactly what R10 approved. R11 compares the principal
list as a sorted list (everything else exact) in its readback and, by one exact patch,
in the deploy launcher's operator baseline check (prerequisites, rollback). Sorted, the
live trust is R10's approved document, so the manifest's trust hash is unchanged. R11
authenticates the exact failed R10 journal into a NEW journal and never writes the
trust policy: it reads it back, proves STS honours it, and only then marks it verified.
"""

import argparse
import copy
import hmac
import json
import subprocess
from pathlib import Path

import phase4_reconcile_r10 as r10
from phase4_contract import DIRECTORY, ROOT, approval, canonical, require, safe_main, session, sha

OLD_HEAD = "15efcbd959175df0fcb99cc1c65e06dc1abbc033"
OLD_HASH = "38eae3a922e0e0a7964a381616ac1b882d55fc79a28b49cfd6816e98f5e9a6ce"
OLD_JOURNAL = "2040ca20d0d44991ffa857cb83a3b401ae6a94c62cb03d18e945438cb4f3a249"
OLD_APPROVAL_HASH = "ab75fd0f9d60a02230ec39fd457d2ef22b6843ff742b519365d3819199bed502"
OLD_APPROVAL = dict(
    manifestSha256=OLD_HASH,
    reference=r10.REFERENCE,
    approvedBy="nabilazahraa",
    approvedHead=OLD_HEAD,
    gate="production_aws",
)
OLD_STATE = r10.NEW_STATE
REFERENCE = "P6-001-PHASE4-20261209-R11"
NEW_STATE = "phase4-execution-state-r11.json"
ROLE = r10.ROLE
READBACK_FAILURE = {
    "errorCode": "LocalValueError",
    "guard": "operator_trust_readback",
    "operation": "stage.recovery",
}
AMENDMENT = {
    "revision": 11,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousApprovalSha256": OLD_APPROVAL_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "stateFilename": NEW_STATE,
    "failedGuard": READBACK_FAILURE["guard"],
    "operatorRole": ROLE,
    "trustSha256": r10.AMENDMENT["trustSha256"],
    "trustComparison": "principal-order-insensitive",
    "trustWrites": 0,
}
CHANGED = {
    "amend_phase4.py",
    "phase4_deploy.py",
    "phase4_reconcile_r7.py",
    "test_phase4_operator_trust_r10.py",
}
ADDED = {"phase4_reconcile_r11.py", "test_phase4_trust_readback_r11.py"}
PREFIX = r10.PREFIX
PROBE_ATTEMPTS, WAIT = 30, 10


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
    raw = blob(PREFIX + "phase4/operation.json")
    require(sha(raw) == OLD_HASH, "previous_manifest_binding")
    manifest = json.loads(raw)
    for name, digest in manifest["filesSha256"].items():
        require(sha(blob(name)) == digest, "previous_package_binding")
    return manifest


def same_meaning(document):
    """R10's approved trust exactly, with only the principal list compared sorted."""
    from phase4_deploy import principal_order

    return canonical(principal_order(document)) == canonical(r10.TRUST)


DEPLOY_HELPER = b'''def principal_order(document):
    """IAM returns a trust policy's principal list in any order; compare it sorted."""
    document = json.loads(json.dumps(document))
    for statement in (
        document.get("Statement") if isinstance(document.get("Statement"), list) else []
    ):
        principal = statement.get("Principal") if isinstance(statement, dict) else None
        if isinstance(principal, dict) and isinstance(principal.get("AWS"), list):
            principal["AWS"] = sorted(principal["AWS"])
    return document


'''


def deploy_patch():
    """R10's deploy launcher plus only the helper and its use in the operator baseline."""
    source = blob(PREFIX + "phase4_deploy.py")
    anchor = b"def install(read, config, manifest, sender, task=None):\n"
    line = b'        and sha(canonical(current["AssumeRolePolicyDocument"]))\n'
    require(source.count(anchor) == 1 and source.count(line) == 1, "exact_patch_anchor")
    return source.replace(anchor, DEPLOY_HELPER + anchor).replace(
        line, b'        and sha(canonical(principal_order(current["AssumeRolePolicyDocument"])))\n'
    )


def r7_dispatch():
    """R10's R7 module plus exactly two R11 dispatch insertions, ahead of R10's."""
    source = blob(PREFIX + "phase4_reconcile_r7.py")
    source = r10.insert_after(
        source,
        b"def verify_revision(manifest):\n",
        b'    if "amendmentR11" in manifest:\n'
        b"        from phase4_reconcile_r11 import verify_revision as verify_r11\n\n"
        b"        return verify_r11(manifest)\n",
    )
    return r10.insert_after(
        source,
        b"def require_reconciled(manifest, path, state, record):\n",
        b'    if "amendmentR11" in manifest:\n'
        b"        from phase4_reconcile_r11 import require_reconciled as require_r11\n\n"
        b"        return require_r11(manifest, path, state, record)\n",
    )


def verify_revision(manifest):
    old = previous_manifest()
    require(manifest.get("amendmentR11") == AMENDMENT, "r11_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR11"}}
        == {k: v for k, v in old.items() if k != "filesSha256"}
        and manifest["prerequisites"]["operatorTrustSha256"]
        == r10.AMENDMENT["trustSha256"]
        == sha(canonical(r10.TRUST)),
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {PREFIX + n for n in ADDED},
        "r11_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    require(
        (DIRECTORY / "phase4_reconcile_r7.py").read_bytes() == r7_dispatch()
        and (DIRECTORY / "phase4_deploy.py").read_bytes() == deploy_patch(),
        "only_exact_r11_dispatch_and_comparison",
    )
    return old


def freeze():
    manifest = previous_manifest()
    names = set(manifest["filesSha256"]) | {PREFIX + n for n in ADDED}
    require(
        names
        == {
            p.relative_to(ROOT).as_posix()
            for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
            if p.name != "operation.json"
        },
        "r11_file_scope",
    )
    manifest["filesSha256"] = {n: sha((ROOT / n).read_bytes()) for n in names}
    manifest["amendmentR11"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def require_history(manifest, path, state, record):
    require(manifest.get("amendmentR11") == AMENDMENT, "r11_amendment_binding")
    h = state.get("reconciliationR11", {})
    previous = h.get("previousJournal", {})
    require(
        h.get("previousJournalSha256") == OLD_JOURNAL
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL
        and h.get("previousApproval") == OLD_APPROVAL
        and h.get("previousApprovalSha256") == OLD_APPROVAL_HASH
        and h.get("approvedHead") == record["approvedHead"]
        and h.get("approvalReference") == record["reference"] == REFERENCE
        and h.get("trustWriteAlreadyAttempted") is True,
        "approved_r11_reconciliation_required",
    )
    old = previous["state"]
    for name in [*(k for k in old if k.startswith("reconciliation")), "r10TrustAttempted"]:
        require(state.get(name) == old.get(name), "prior_history_changed")
    require(
        state.get("r10TrustAttempted") is True
        and state.get("r10Failure") == old.get("r10Failure") == READBACK_FAILURE
        and state.get("publicationAttempts") == old["publicationAttempts"] == 2
        and state.get("apiTaskArn") == old["apiTaskArn"] == r10.r9.TASK
        and state.get("dormantApplied") == old["dormantApplied"] == r10.r9.APPLIED
        and old.get("completed") == ["prerequisites", "publish-api", "dormant"]
        and state["completed"][:3] == old["completed"],
        "r11_checkpoint_changed",
    )
    # The embedded R10 journal still satisfies every R10/R9 binding under R10's approval.
    r10.require_history(previous_manifest(), ROOT / "infra/.tools" / OLD_STATE, old, OLD_APPROVAL)
    expected = ROOT / "infra/.tools" / NEW_STATE
    if state.get("authorizedRecoveries"):
        expected = (
            ROOT
            / "infra/.tools"
            / (
                "phase4-execution-recovery-"
                + sha(canonical(state["authorizedRecoveries"][-1]["plan"]))
                + ".json"
            )
        )
    require(path.resolve() == expected.resolve(), "r11_state_path")


def require_reconciled(manifest, path, state, record):
    """Every later stage requires the read-back, STS-proven trust before it starts."""
    require_history(manifest, path, state, record)
    require(state.get("r11TrustVerified") is True, "r11_operator_trust_required")


def authenticate(raw, password):
    wrapper = json.loads(raw)
    key = r10.r9.r7.r6.r4.r1.journal_key(password, OLD_HASH)
    require(
        set(wrapper) == {"state", "mac"}
        and hmac.compare_digest(
            hmac.digest(key, canonical(wrapper["state"]), "sha256").hex(), wrapper["mac"]
        )
        and wrapper["state"]["manifest"] == OLD_HASH,
        "execution_journal_binding",
    )
    return wrapper["state"]


def live_preflight(read, config, manifest, sender):
    """Read-only: R10's checkpoint checks, plus a live trust meaning exactly what R10 approved."""
    r10.live_preflight(read, config, manifest, sender)
    require(same_meaning(r10.trust(read, config)), "operator_trust_meaning")


def reconcile(tools, password, digest, record, check):
    require(tools.resolve() == (ROOT / "infra/.tools").resolve(), "r11_journal_directory")
    target = tools / NEW_STATE
    require(not target.exists(), "r11_reconciliation_already_exists")
    require(record["reference"] == REFERENCE, "r11_approval_required")
    paths = sorted(tools.glob("phase4-execution-state*.json")) + sorted(
        tools.glob("phase4-approval*.json")
    )
    raws = {p: p.read_bytes() for p in paths}
    source = tools / OLD_STATE
    approval_raw = raws.get(tools / "phase4-approval-r10.json", b"")
    require(
        sha(raws.get(source, b"")) == OLD_JOURNAL
        and sha(approval_raw) == OLD_APPROVAL_HASH
        and json.loads(approval_raw) == OLD_APPROVAL,
        "r10_failure_binding",
    )
    state = authenticate(raws[source], password)
    r10.require_history(previous_manifest(), source, state, OLD_APPROVAL)
    require(
        state.get("completed") == ["prerequisites", "publish-api", "dormant"]
        and not state.get("attempting")
        and not state.get("failure")
        and state.get("r10TrustAttempted") is True
        and not state.get("r10TrustApplied")
        and state.get("r10Failure") == READBACK_FAILURE
        and not state.get("privateRuns")
        and not state.get("otpChallengeRequested")
        and not state.get("authorizedRecoveries")
        and not state.get("recoveryRestriction")
        and "reconciliationR11" not in state,
        "only_reviewed_r10_readback_failure_recoverable",
    )
    check(state)
    require(
        all(p.read_bytes() == raw for p, raw in raws.items()), "journals_changed_during_preflight"
    )
    state = copy.deepcopy(state)
    state["manifest"] = digest
    state["reconciliationR11"] = {
        "previousJournal": json.loads(raws[source]),
        "previousJournalSha256": OLD_JOURNAL,
        "previousApproval": OLD_APPROVAL,
        "previousApprovalSha256": OLD_APPROVAL_HASH,
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "trustWriteAlreadyAttempted": True,
        "preservedFilesSha256": {p.name: sha(raw) for p, raw in raws.items()},
    }
    # The R10 attempt flag and failure stay as evidence; nothing is cleared.
    r10.r9.r7.r6.r4.r3.write_exclusive(target, state, password, digest)
    return state


def verify_trust(read, config, state, path, key, caller, sleep=None):
    """No trust write: same-meaning readback, then an STS probe, then the durable flag."""
    import time

    from phase4_deploy import save

    require(
        state.get("completed") == ["prerequisites", "publish-api", "dormant"]
        and not state.get("attempting")
        and state.get("r10TrustAttempted") is True
        and not state.get("r11TrustVerified"),
        "r11_trust_state",
    )
    # The probe must prove the newly trusted principal, not merely the active profile.
    require(caller == r10.NABILA, "r11_probe_identity")
    require(same_meaning(r10.trust(read, config)), "operator_trust_readback")
    probe(read, config, sleep=sleep or time.sleep)
    state["r11TrustVerified"] = True
    save(path, state, key)


def probe(read, config, sleep):
    """Side-effect-free AssumeRole into the exact operator; credentials are discarded."""
    from phase4_contract import OPERATOR

    sts = read.client("sts", config=config)
    for attempt in range(PROBE_ATTEMPTS):
        try:
            sts.assume_role(
                RoleArn=OPERATOR, RoleSessionName="P6Phase4R11Probe", DurationSeconds=900
            )
            return
        except Exception:
            if attempt == PROBE_ATTEMPTS - 1:
                raise
            sleep(WAIT)


def main():
    from phase4_contract import verify_package
    from phase4_deploy import journal, save, sender_settings
    from phase4_diagnostics import bind_failure_sink, set_stage

    set_stage("recovery")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--profile", default="marathon-dev")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prepare-journal", action="store_true")
    modes.add_argument("--verify-trust", action="store_true")
    args = parser.parse_args()
    file = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(file)
    verify_revision(manifest)
    if not (args.prepare_journal or args.verify_trust):
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(args.approval is not None, "r11_approval_required")
    manifest, digest, record = approval(file, args.approval)
    require(record["reference"] == REFERENCE, "r11_approval_required")
    read, config, identity = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    tools = ROOT / "infra/.tools"
    if args.prepare_journal:
        sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
        reconcile(
            tools,
            password,
            digest,
            record,
            lambda state: live_preflight(read, config, manifest, sender),
        )
        print(
            json.dumps({"reconciled": True, "awsMutations": 0, "existingJournalsPreserved": True})
        )
        return
    path = tools / NEW_STATE
    require(path.exists(), "r11_journal_required")
    key = r10.r9.r7.r6.r4.r1.journal_key(password, digest)
    state = journal(path, digest, key)
    require_history(manifest, path, state, record)

    def failure(report):
        state["r11Failure"] = report
        save(path, state, key)

    bind_failure_sink(failure)
    verify_trust(read, config, state, path, key, identity["Arn"])
    print(json.dumps({"operatorTrustVerified": True, "trustWrites": 0}))


if __name__ == "__main__":
    safe_main(main)
