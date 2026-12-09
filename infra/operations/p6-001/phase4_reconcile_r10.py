"""R10: trust nabila-admin to assume the exact deployment operator; recover denied migrate.

R9 completed the dormant stage. The migrate stage then stopped at sts.assume_role with
AccessDenied, before any private task: the operator role trusted only shaheer-admin.
R10 adds nabila-admin to that trust policy (shaheer-admin stays), binds the new trust
hash, and authenticates the exact failed R9 journal into a NEW journal that clears only
that side-effect-free migrate attempt. Nothing else changes.
"""

import argparse
import copy
import hmac
import json
import subprocess
from pathlib import Path

import phase4_reconcile_r9 as r9
from phase4_contract import DIRECTORY, ROOT, approval, canonical, require, safe_main, session, sha

OLD_HEAD = "330bef37263608a36c0037b8f9623b4ce8928517"
OLD_HASH = "f1ba12c5a48cb6ce3f5a406810af40bb2c32d303618cfdd8c05181aa35fa7efe"
OLD_JOURNAL = "bc275fd3c95fd2e7eb6559610c020b2554597c08c728b2d638ddd175e92cd7b3"
OLD_APPROVAL_HASH = "a1f1d8361101a54b8687a12af576f0f0f475c61aa92c94fcb77a456375691349"
OLD_APPROVAL = dict(
    manifestSha256=OLD_HASH,
    reference=r9.REFERENCE,
    approvedBy="nabilazahraa",
    approvedHead=OLD_HEAD,
    gate="production_aws",
)
OLD_STATE = r9.NEW_STATE
REFERENCE = "P6-001-PHASE4-20261209-R10"
NEW_STATE = "phase4-execution-state-r10.json"
ROLE = "MarathonPhotoDevDeploymentOperator"
SHAHEER = "arn:aws:iam::089296488629:user/shaheer-admin"
NABILA = "arn:aws:iam::089296488629:user/nabila-admin"
OLD_TRUST = {
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": {"AWS": SHAHEER}, "Action": "sts:AssumeRole"}],
}
TRUST = {
    "Version": "2012-10-17",
    "Statement": [
        {"Effect": "Allow", "Principal": {"AWS": [NABILA, SHAHEER]}, "Action": "sts:AssumeRole"}
    ],
}
OLD_TRUST_SHA = "c2556844d27e8005be975d0e9b5dea1425185044c8ed7424699d20c0c1163b5e"
FAILURE = {"errorCode": "AccessDenied", "operation": "sts.assume_role"}
EVENT = {
    "eventId": "fd305c6c-1277-4d19-ba8b-3b94d9079cb3",
    "requestID": "2fb927fd-ac9a-454c-bee5-fcd65236f589",
    "eventTime": "2026-12-09T04:57:18Z",
}
NO_RUN_TASK_SINCE = "2026-12-09T04:30:00Z"
AMENDMENT = {
    "revision": 10,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousApprovalSha256": OLD_APPROVAL_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "stateFilename": NEW_STATE,
    "failedStage": "migrate",
    "failedOperation": FAILURE["operation"],
    "failedErrorCode": FAILURE["errorCode"],
    "cloudTrailEvent": EVENT,
    "operatorRole": ROLE,
    "previousTrustSha256": OLD_TRUST_SHA,
    "trustSha256": sha(canonical(TRUST)),
    "addedPrincipal": NABILA,
    "retainedPrincipal": SHAHEER,
}
CHANGED = {
    "amend_phase4.py",
    "phase4_reconcile_r7.py",
    "phase4_diagnostics.py",
    "test_phase4_private_task_r9.py",
}
ADDED = {"phase4_reconcile_r10.py", "test_phase4_operator_trust_r10.py"}
PREFIX = r9.PREFIX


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


def insert_after(source, anchor, text):
    require(source.count(anchor) == 1, "exact_patch_anchor")
    return source.replace(anchor, anchor + text)


def r7_dispatch():
    """R9's R7 module plus exactly two R10 dispatch insertions, ahead of R9's."""
    source = blob(PREFIX + "phase4_reconcile_r7.py")
    source = insert_after(
        source,
        b"def verify_revision(manifest):\n",
        b'    if "amendmentR10" in manifest:\n'
        b"        from phase4_reconcile_r10 import verify_revision as verify_r10\n\n"
        b"        return verify_r10(manifest)\n",
    )
    return insert_after(
        source,
        b"def require_reconciled(manifest, path, state, record):\n",
        b'    if "amendmentR10" in manifest:\n'
        b"        from phase4_reconcile_r10 import require_reconciled as require_r10\n\n"
        b"        return require_r10(manifest, path, state, record)\n",
    )


def diagnostics():
    """R9's diagnostics plus only the trust-policy update method."""
    return insert_after(
        blob(PREFIX + "phase4_diagnostics.py"),
        b'        "put_role_policy",\n',
        b'        "update_assume_role_policy",\n',
    )


def verify_revision(manifest):
    old = previous_manifest()
    require(manifest.get("amendmentR10") == AMENDMENT, "r10_amendment_binding")
    require(
        {
            k: v
            for k, v in manifest.items()
            if k not in {"filesSha256", "amendmentR10", "prerequisites"}
        }
        == {k: v for k, v in old.items() if k not in {"filesSha256", "prerequisites"}},
        "release_scope_changed",
    )
    require(
        manifest["prerequisites"]
        == {**old["prerequisites"], "operatorTrustSha256": AMENDMENT["trustSha256"]}
        and old["prerequisites"]["operatorTrustSha256"]
        == OLD_TRUST_SHA
        == sha(canonical(OLD_TRUST)),
        "only_operator_trust_binding_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {PREFIX + n for n in ADDED},
        "r10_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    require(
        (DIRECTORY / "phase4_reconcile_r7.py").read_bytes() == r7_dispatch()
        and (DIRECTORY / "phase4_diagnostics.py").read_bytes() == diagnostics(),
        "only_exact_r10_dispatch_and_method",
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
        "r10_file_scope",
    )
    manifest["filesSha256"] = {n: sha((ROOT / n).read_bytes()) for n in names}
    manifest["prerequisites"]["operatorTrustSha256"] = AMENDMENT["trustSha256"]
    manifest["amendmentR10"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def without_r10(manifest):
    return {k: v for k, v in manifest.items() if k != "amendmentR10"}


def require_history(manifest, path, state, record):
    require(manifest.get("amendmentR10") == AMENDMENT, "r10_amendment_binding")
    h = state.get("reconciliationR10", {})
    previous = h.get("previousJournal", {})
    require(
        h.get("previousJournalSha256") == OLD_JOURNAL
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL
        and h.get("previousApproval") == OLD_APPROVAL
        and h.get("previousApprovalSha256") == OLD_APPROVAL_HASH
        and h.get("approvedHead") == record["approvedHead"]
        and h.get("approvalReference") == record["reference"] == REFERENCE
        and h.get("deniedBeforeAnyPrivateTask") is True,
        "approved_r10_reconciliation_required",
    )
    old = previous["state"]
    for name in [
        "reconciliation",
        "reconciliationR2",
        "reconciliationR3",
        "reconciliationR4",
        "reconciliationR5",
        "reconciliationR6",
        "reconciliationR7",
        "reconciliationR8",
        "reconciliationR9",
    ]:
        require(state.get(name) == old.get(name), "prior_history_changed")
    require(
        state.get("publicationAttempts") == old["publicationAttempts"] == 2
        and state.get("apiTaskArn") == old["apiTaskArn"] == r9.TASK
        and state.get("dormantApplied") == old["dormantApplied"] == r9.APPLIED
        and old.get("completed") == ["prerequisites", "publish-api", "dormant"]
        and state["completed"][:3] == old["completed"],
        "r10_checkpoint_changed",
    )
    # The embedded R9 checkpoint still satisfies every R9/R8/R7 binding under R9's approval.
    r9.require_reconciled(
        without_r10(manifest), ROOT / "infra/.tools" / OLD_STATE, old, OLD_APPROVAL
    )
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
    require(path.resolve() == expected.resolve(), "r10_state_path")


def require_reconciled(manifest, path, state, record):
    """Every later stage requires the applied, read-back trust before it starts."""
    require_history(manifest, path, state, record)
    require(state.get("r10TrustApplied") is True, "r10_operator_trust_required")


def authenticate(raw, password):
    wrapper = json.loads(raw)
    key = r9.r7.r6.r4.r1.journal_key(password, OLD_HASH)
    require(
        set(wrapper) == {"state", "mac"}
        and hmac.compare_digest(
            hmac.digest(key, canonical(wrapper["state"]), "sha256").hex(), wrapper["mac"]
        )
        and wrapper["state"]["manifest"] == OLD_HASH,
        "execution_journal_binding",
    )
    return wrapper["state"]


def trust(read, config):
    return read.client("iam", config=config).get_role(RoleName=ROLE)["Role"][
        "AssumeRolePolicyDocument"
    ]


def live_preflight(read, config, manifest, sender):
    """Read-only: the exact denied call, no private task since, unchanged checkpoint."""
    from datetime import datetime

    found = []
    for page in (
        read.client("cloudtrail", config=config)
        .get_paginator("lookup_events")
        .paginate(
            LookupAttributes=[{"AttributeKey": "EventId", "AttributeValue": EVENT["eventId"]}]
        )
    ):
        found.extend(page["Events"])
    require(len(found) == 1, "denied_event_required")
    event = json.loads(found[0]["CloudTrailEvent"])
    require(
        event.get("eventSource") == "sts.amazonaws.com"
        and event.get("eventName") == "AssumeRole"
        and event.get("errorCode") == "AccessDenied"
        and event.get("requestID") == EVENT["requestID"]
        and event.get("eventTime") == EVENT["eventTime"]
        and event.get("recipientAccountId") == "089296488629"
        and event.get("userIdentity", {}).get("arn") == NABILA,
        "denied_event_changed",
    )
    runs = []
    for page in (
        read.client("cloudtrail", config=config)
        .get_paginator("lookup_events")
        .paginate(
            LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": "RunTask"}],
            StartTime=datetime.fromisoformat(NO_RUN_TASK_SINCE.replace("Z", "+00:00")),
        )
    ):
        runs.extend(page["Events"])
    require(not runs, "private_task_after_checkpoint")
    services = read.client("ecs", config=config).describe_services(
        cluster=r9.CLUSTER, services=["marathon-photo-dev-api"]
    )
    require(
        not services.get("failures")
        and len(services["services"]) == 1
        and services["services"][0]["taskDefinition"] == manifest["rollback"]["apiTaskArn"],
        "api_service_moved",
    )
    present = read.client("iam", config=config).get_role_policy(
        RoleName=ROLE, PolicyName="P6Phase4Release"
    )["PolicyDocument"]
    require(canonical(present) == canonical(r9.grant(manifest, sender)), "r9_final_grant_changed")


def reconcile(tools, password, digest, record, check):
    require(tools.resolve() == (ROOT / "infra/.tools").resolve(), "r10_journal_directory")
    target = tools / NEW_STATE
    require(not target.exists(), "r10_reconciliation_already_exists")
    require(record["reference"] == REFERENCE, "r10_approval_required")
    paths = sorted(tools.glob("phase4-execution-state*.json")) + sorted(
        tools.glob("phase4-approval*.json")
    )
    raws = {p: p.read_bytes() for p in paths}
    source = tools / OLD_STATE
    approval_raw = raws.get(tools / "phase4-approval-r9.json", b"")
    require(
        sha(raws.get(source, b"")) == OLD_JOURNAL
        and sha(approval_raw) == OLD_APPROVAL_HASH
        and json.loads(approval_raw) == OLD_APPROVAL,
        "r9_failure_binding",
    )
    state = authenticate(raws[source], password)
    r9.require_reconciled(previous_manifest(), source, state, OLD_APPROVAL)
    require(
        state.get("completed") == ["prerequisites", "publish-api", "dormant"]
        and state.get("attempting") == "migrate"
        and state.get("failure") == FAILURE
        and state.get("r9FinalGrantAttempted") is True
        and not state.get("privateRuns")
        and not state.get("otpChallengeRequested")
        and not state.get("authorizedRecoveries")
        and not state.get("recoveryRestriction")
        and "reconciliationR10" not in state,
        "only_reviewed_r9_migrate_denial_recoverable",
    )
    check(state)
    require(
        all(p.read_bytes() == raw for p, raw in raws.items()), "journals_changed_during_preflight"
    )
    state = copy.deepcopy(state)
    state["manifest"] = digest
    state["reconciliationR10"] = {
        "previousJournal": json.loads(raws[source]),
        "previousJournalSha256": OLD_JOURNAL,
        "previousApproval": OLD_APPROVAL,
        "previousApprovalSha256": OLD_APPROVAL_HASH,
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "deniedBeforeAnyPrivateTask": True,
        "preservedFilesSha256": {p.name: sha(raw) for p, raw in raws.items()},
    }
    # Only the proven side-effect-free migrate attempt is cleared, in a NEW journal.
    state.pop("attempting")
    state.pop("failure")
    r9.r7.r6.r4.r3.write_exclusive(target, state, password, digest)
    return state


def apply_trust(read, config, state, path, key):
    """One trust write with a durable attempt flag; ambiguous outcome is readback-only."""
    from phase4_deploy import save

    require(
        state.get("completed") == ["prerequisites", "publish-api", "dormant"]
        and not state.get("attempting")
        and not state.get("r10TrustApplied"),
        "r10_trust_state",
    )
    if not state.get("r10TrustAttempted"):
        require(sha(canonical(trust(read, config))) == OLD_TRUST_SHA, "operator_trust_baseline")
        state["r10TrustAttempted"] = True
        save(path, state, key)
        read.client("iam", config=config).update_assume_role_policy(
            RoleName=ROLE, PolicyDocument=canonical(TRUST).decode()
        )
    require(canonical(trust(read, config)) == canonical(TRUST), "operator_trust_readback")
    # Trust changes propagate eventually: prove STS honours it before any stage relies on it.
    probe(read, config)
    state["r10TrustApplied"] = True
    save(path, state, key)


def probe(read, config, attempts=6, wait=10, sleep=None):
    """Side-effect-free AssumeRole into the exact operator; credentials are discarded."""
    import time

    from phase4_contract import OPERATOR

    sts = read.client("sts", config=config)
    for attempt in range(attempts):
        try:
            sts.assume_role(
                RoleArn=OPERATOR, RoleSessionName="P6Phase4R10Probe", DurationSeconds=900
            )
            return
        except Exception:
            if attempt == attempts - 1:
                raise
            (sleep or time.sleep)(wait)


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
    modes.add_argument("--apply-trust", action="store_true")
    args = parser.parse_args()
    file = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(file)
    verify_revision(manifest)
    if not (args.prepare_journal or args.apply_trust):
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(args.approval is not None, "r10_approval_required")
    manifest, digest, record = approval(file, args.approval)
    require(record["reference"] == REFERENCE, "r10_approval_required")
    read, config, _ = session(args.profile)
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
    require(path.exists(), "r10_journal_required")
    key = r9.r7.r6.r4.r1.journal_key(password, digest)
    state = journal(path, digest, key)
    require_history(manifest, path, state, record)

    def failure(report):
        state["r10Failure"] = report
        save(path, state, key)

    bind_failure_sink(failure)
    apply_trust(read, config, state, path, key)
    print(json.dumps({"operatorTrustApplied": True}))


if __name__ == "__main__":
    safe_main(main)
