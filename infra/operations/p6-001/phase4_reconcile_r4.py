"""Exact bootstrap read amendment; preserve successful publication and stack updates."""

import argparse
import copy
import json
import subprocess
from pathlib import Path

import phase4_reconcile as r1
import phase4_reconcile_r3 as r3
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
from phase4_diagnostics import bind_failure_sink, set_stage

OLD_HEAD = "ed1010d4aa72cf3292acf42f401297f0729c9b2c"
OLD_HASH = "d51f5c569adf8f4a1957a7b184e90e29f8b0e8b2bf72e717168f5d22d300849b"
OLD_JOURNAL = "bb35a484e24a30d9a9a520f5d58abf4fb50fe90d3012bf2fb3a7567efcc15afb"
OLD_APPROVAL = {
    "reference": "P6-001-PHASE4-20261208-R3",
    "approvedBy": "Shaheer Tariq",
    "approvedHead": OLD_HEAD,
    "manifestSha256": OLD_HASH,
    "gate": "production_aws",
}
REFERENCE = "P6-001-PHASE4-20261208-R4"
NEW_STATE = "phase4-execution-state-r4.json"
APPLIED = ["SecurityFoundation", "Application"]
SSM_STATEMENT = {
    "Sid": "ExactBootstrapVersionRead",
    "Effect": "Allow",
    "Action": "ssm:GetParameters",
    "Resource": "arn:aws:ssm:us-east-1:089296488629:parameter/cdk-bootstrap/hnb659fds/version",
    "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}},
}
AMENDMENT = {
    "revision": 4,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "previousApprovalReference": OLD_APPROVAL["reference"],
    "stateFilename": NEW_STATE,
    "completedStages": ["prerequisites", "publish-api"],
    "verifiedAppliedStacks": APPLIED,
    "resumeStack": "HostedSecurity",
    "permission": SSM_STATEMENT,
}
PREFIX = "infra/operations/p6-001/"
CHANGED = {
    "amend_phase4.py",
    "phase4_deploy.py",
    "phase4_reconcile.py",
    "phase4_reconcile_r3.py",
    "phase4/operator.policy.template.json",
}
ADDED = {"phase4_reconcile_r4.py", "test_phase4_bootstrap_r4.py"}


def old_blob(relative):
    result = subprocess.run(
        ["git", "show", OLD_HEAD + ":" + relative], cwd=ROOT, capture_output=True
    )
    require(result.returncode == 0, "previous_history_required")
    return result.stdout


def previous_manifest():
    merged = subprocess.run(
        ["git", "merge-base", "--is-ancestor", OLD_HEAD, "origin/main"],
        cwd=ROOT,
        capture_output=True,
    )
    require(merged.returncode == 0, "previous_human_merge_required")
    raw = old_blob(r1.MANIFEST_PATH)
    require(sha(raw) == OLD_HASH, "previous_manifest_binding")
    manifest = json.loads(raw)
    for name, digest in manifest["filesSha256"].items():
        require(sha(old_blob(name)) == digest, "previous_package_binding")
    return manifest


def verify_revision(manifest):
    if "amendmentR7" in manifest:
        from phase4_reconcile_r7 import verify_revision as verify_r7

        return verify_r7(manifest)
    if "amendmentR6" in manifest:
        from phase4_reconcile_r6 import verify_revision as verify_r6

        return verify_r6(manifest)
    if "amendmentR5" in manifest:
        from phase4_reconcile_r5 import verify_revision as verify_r5

        return verify_r5(manifest)
    old = previous_manifest()
    require(manifest.get("amendmentR4") == AMENDMENT, "r4_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR4"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {PREFIX + n for n in ADDED},
        "r4_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    before = json.loads(old_blob(PREFIX + "phase4/operator.policy.template.json"))
    expected = copy.deepcopy(before)
    expected["Statement"].insert(1, SSM_STATEMENT)
    require(
        json.loads((DIRECTORY / "phase4/operator.policy.template.json").read_bytes()) == expected,
        "only_exact_bootstrap_read_allowed",
    )
    return old


def freeze():
    manifest = previous_manifest()
    names = set(manifest["filesSha256"]) | {PREFIX + n for n in ADDED}
    actual = {
        p.relative_to(ROOT).as_posix()
        for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
        if p.name != "operation.json"
    }
    require(names == actual, "r4_file_scope")
    for name in names:
        manifest["filesSha256"][name] = sha((ROOT / name).read_bytes())
    manifest["amendmentR4"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def authenticate_previous(raw, tools, password):
    from phase4_deploy import journal

    require(sha(raw) == OLD_JOURNAL, "r3_journal_changed")
    source = tools / r3.NEW_STATE
    state = journal(source, OLD_HASH, r1.journal_key(password, OLD_HASH))
    require(
        state["completed"] == ["prerequisites", "publish-api"]
        and state.get("attempting") == "dormant"
        and state.get("dormantApplied") == APPLIED
        and state.get("publicationAttempts") == 2
        and not state.get("privateRuns")
        and not state.get("otpChallengeRequested"),
        "only_reviewed_dormant_failure_recoverable",
    )
    r3.require_reconciled({"amendmentR3": r3.AMENDMENT}, source, state, OLD_APPROVAL)
    original = r3.authenticate_previous(
        (tools / r3.r2.NEW_STATE).read_bytes(),
        (tools / "phase4-execution-state.json").read_bytes(),
        (tools / r1.NEW_STATE).read_bytes(),
        password,
    )
    require(state["reconciliationR3"]["previousJournal"] == original, "prior_history_changed")
    require(json.loads(raw)["state"] == state, "r3_source_read_changed")
    return json.loads(raw)


def require_reconciled(manifest, path, state, record):
    if "amendmentR7" in manifest:
        from phase4_reconcile_r7 import require_reconciled as require_r7

        return require_r7(manifest, path, state, record)
    if "amendmentR6" in manifest:
        from phase4_reconcile_r6 import require_reconciled as require_r6

        return require_r6(manifest, path, state, record)
    state_name, reference = NEW_STATE, REFERENCE
    if "amendmentR5" in manifest:
        from phase4_reconcile_r5 import NEW_STATE as r5_state
        from phase4_reconcile_r5 import REFERENCE as r5_reference
        from phase4_reconcile_r5 import require_history

        require_history(manifest, state)
        state_name, reference = r5_state, r5_reference
    require(manifest.get("amendmentR4") == AMENDMENT, "r4_amendment_binding")
    history = state.get("reconciliationR4", {})
    previous = history.get("previousJournal", {})
    require(
        history.get("previousManifestSha256") == OLD_HASH
        and history.get("previousJournalSha256") == OLD_JOURNAL
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL
        and history.get("approvedHead") == record["approvedHead"]
        and history.get("approvalReference") == record["reference"] == reference
        and history.get("readOnlyPreflightsPassed") is True,
        "approved_r4_reconciliation_required",
    )
    for name in ["reconciliation", "reconciliationR2", "reconciliationR3"]:
        require(state.get(name) == previous["state"].get(name), "prior_history_changed")
    require(state.get("publicationAttempts") == 2, "publication_budget_changed")
    expected = ROOT / "infra/.tools" / state_name
    if state.get("authorizedRecoveries"):
        plan = state["authorizedRecoveries"][-1]["plan"]
        expected = (
            ROOT / "infra/.tools" / ("phase4-execution-recovery-" + sha(canonical(plan)) + ".json")
        )
    require(path.resolve() == expected.resolve(), "r4_state_path")


def prior_operator_policy(sender):
    from phase4_deploy import resolve

    operator = json.loads(old_blob(PREFIX + "phase4/operator.policy.template.json"))
    operator["Statement"] = [
        s for s in operator["Statement"] if s["Sid"] not in {"PrivateTaskRun", "PrivateTaskPass"}
    ]
    return resolve(operator, {"SenderAddress": sender}, {})


def installed_baseline(read, config, manifest, sender):
    from phase4_deploy import PHASE4, resolved_policies

    baseline = json.loads((PHASE4 / "reconciliation-baseline.json").read_bytes())
    docs = resolved_policies(read, config, manifest, sender)
    baseline["roles"]["MarathonPhotoDev-DemoApi"]["inline"]["DemoApiRoleDefaultPolicy5BF8A044"] = (
        sha(canonical(docs[4]))
    )
    arn = "arn:aws:iam::089296488629:policy/marathon-photo/dev/RuntimeBoundary"
    iam = read.client("iam", config=config)
    versions = r1.no_truncation(iam.list_policy_versions(PolicyArn=arn), "Versions")
    meta = iam.get_policy(PolicyArn=arn)["Policy"]
    ids = sorted(v["VersionId"] for v in versions)
    old = baseline["managed"][arn]
    if "amendmentR5" in manifest:
        from phase4_reconcile_r5 import verify_runtime_transition

        retained = iam.get_policy_version(PolicyArn=arn, VersionId="v3")["PolicyVersion"][
            "Document"
        ]
        current = iam.get_policy_version(PolicyArn=arn, VersionId="v4")["PolicyVersion"]["Document"]
        verify_runtime_transition(arn, meta, versions, retained, old["sha256"], current, docs[3])
    else:
        require(
            set(ids) > set(old["versions"])
            and len(ids) == len(old["versions"]) + 1
            and meta["DefaultVersionId"] not in old["versions"],
            "applied_runtime_boundary_versions_changed",
        )
    baseline["managed"][arn] = {
        "versions": ids,
        "defaultVersion": meta["DefaultVersionId"],
        "sha256": sha(canonical(docs[3])),
    }
    return r3.installed_prerequisites(
        read, config, manifest, baseline=baseline, operator_policy=prior_operator_policy(sender)
    )


def live_preflight(read, config, manifest, artifacts):
    from phase4_deploy import dormant_pending, sender_settings

    sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
    baseline = installed_baseline(read, config, manifest, sender)
    r1.live_preflights(read, config, manifest, baseline=baseline, applied=APPLIED)
    dormant_pending(
        read.client("cloudformation", config=config), manifest, {"dormantApplied": APPLIED}, sender
    )
    publication = r3.publication_preflight(read, config, manifest, artifacts)
    require(
        publication["identicalTagPresent"]
        and publication["verifiedAvailableBlobs"] == publication["totalBlobs"],
        "completed_publication_changed",
    )


def reconcile(
    tools,
    password,
    digest,
    record,
    check,
    *,
    state_name=NEW_STATE,
    reference=REFERENCE,
    amendment_history=None,
):
    require(tools.resolve() == (ROOT / "infra/.tools").resolve(), "r4_journal_directory")
    target = tools / state_name
    require(not target.exists(), "r4_reconciliation_already_exists")
    paths = [
        tools / n
        for n in ["phase4-execution-state.json", r1.NEW_STATE, r3.r2.NEW_STATE, r3.NEW_STATE]
    ]
    raws = [p.read_bytes() for p in paths]
    previous = authenticate_previous(raws[-1], tools, password)
    require(record["reference"] == reference, "r4_approval_required")
    check()
    require([p.read_bytes() for p in paths] == raws, "journals_changed_during_preflight")
    state = copy.deepcopy(previous["state"])
    state["manifest"] = digest
    state.pop("attempting")
    state["reconciliationR4"] = {
        "previousJournal": previous,
        "previousManifestSha256": OLD_HASH,
        "previousJournalSha256": OLD_JOURNAL,
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "readOnlyPreflightsPassed": True,
    }
    if amendment_history is not None:
        state["reconciliationR5"] = amendment_history
    r3.write_exclusive(target, state, password, digest)
    return state


def verify_permission(read, config, manifest, sender):
    from phase4_deploy import POLICY, policy

    actual = read.client("iam", config=config).get_role_policy(
        RoleName="MarathonPhotoDevDeploymentOperator", PolicyName=POLICY
    )["PolicyDocument"]
    require(canonical(actual) == canonical(policy(manifest, sender)), "bootstrap_policy_mismatch")


def apply_permission(read, config, manifest, state, path, key, sender):
    from phase4_deploy import POLICY, policy, save, validate_policies

    require(
        state["completed"] == ["prerequisites", "publish-api"]
        and state.get("dormantApplied") == APPLIED
        and not state.get("attempting")
        and not state.get("recoveryRestriction"),
        "bootstrap_permission_stage",
    )
    if state.get("bootstrapPermissionAttempted"):
        # An ambiguous ACK permits readback only, never another policy write.
        verify_permission(read, config, manifest, sender)
    else:
        installed_baseline(read, config, manifest, sender)
        validate_policies(read, config, manifest, sender)
        iam = read.client("iam", config=config)
        size = len(canonical(policy(manifest, sender)))
        for name, digest in manifest["prerequisites"]["existingOperatorPolicies"].items():
            doc = iam.get_role_policy(
                RoleName="MarathonPhotoDevDeploymentOperator", PolicyName=name
            )["PolicyDocument"]
            require(sha(canonical(doc)) == digest, "operator_policy_baseline")
            size += len(canonical(doc))
        require(size <= 10240, "operator_aggregate_policy_size")
        state["bootstrapPermissionAttempted"] = True
        save(path, state, key)
        iam.put_role_policy(
            RoleName="MarathonPhotoDevDeploymentOperator",
            PolicyName=POLICY,
            PolicyDocument=canonical(policy(manifest, sender)).decode(),
        )
        verify_permission(read, config, manifest, sender)
    state["bootstrapPermissionApplied"] = True
    save(path, state, key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--old-approval", type=Path)
    parser.add_argument("--superseded-approval", type=Path)
    parser.add_argument("--profile", default="marathon-dev")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prepare-journal", action="store_true")
    modes.add_argument("--apply-permission", action="store_true")
    parser.add_argument(
        "--artifacts", type=Path, default=ROOT / "infra/.tools/phase4-artifacts-47919628465/api"
    )
    args = parser.parse_args()
    set_stage("recovery")
    path = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(path)
    verify_revision(manifest)
    if not (args.prepare_journal or args.apply_permission):
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(args.approval is not None, "r4_approval_required")
    manifest, digest, record = approval(path, args.approval)
    state_name, reference = NEW_STATE, REFERENCE
    if "amendmentR5" in manifest:
        from phase4_reconcile_r5 import NEW_STATE as r5_state
        from phase4_reconcile_r5 import REFERENCE as r5_reference

        state_name, reference = r5_state, r5_reference
    require(record["reference"] == reference, "r4_approval_required")
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    tools = ROOT / "infra/.tools"
    if args.prepare_journal:
        require(
            args.old_approval is not None
            and json.loads(args.old_approval.read_bytes()) == OLD_APPROVAL,
            "r3_approval_binding",
        )

        def check():
            live_preflight(read, config, manifest, args.artifacts)

        if "amendmentR5" in manifest:
            from phase4_reconcile_r5 import reconcile as reconcile_r5

            require(args.superseded_approval is not None, "superseded_approval_required")
            reconcile_r5(tools, args.superseded_approval, password, digest, record, check)
        else:
            reconcile(tools, password, digest, record, check)
        print(
            json.dumps({"reconciled": True, "existingJournalsPreserved": True, "awsMutations": 0})
        )
    else:
        from phase4_deploy import journal, save, sender_settings

        target = tools / state_name
        key = r1.journal_key(password, digest)
        state = journal(target, digest, key)
        require_reconciled(manifest, target, state, record)

        def failure(report):
            state["failure"] = report
            save(target, state, key)

        bind_failure_sink(failure)
        sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
        apply_permission(read, config, manifest, state, target, key, sender)
        print(json.dumps({"bootstrapPermissionApplied": True}))


if __name__ == "__main__":
    safe_main(main)
