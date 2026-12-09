"""Exact failed-write recovery and semantics-preserving policy compaction."""

import argparse
import copy
import json
from pathlib import Path

import phase4_reconcile_r6 as r6
from phase4_contract import DIRECTORY, ROOT, approval, canonical, require, safe_main, session, sha

OLD_HEAD = "92abc5aaa56d0ce47ac4d70bb9cb565b7598eee8"
OLD_HASH = "7d6fc85ac84d6f02dde44bf0ebb74d2809350244184873ce65ec1ef716e3c225"
OLD_JOURNAL = "2423ae275a9a89b5576e2ea652188d2db9f69fae23c2695b0bad1bb69bdfdf89"
OLD_APPROVAL = dict(
    reference=r6.REFERENCE,
    approvedBy="Shaheer Tariq",
    approvedHead=OLD_HEAD,
    manifestSha256=OLD_HASH,
    gate="production_aws",
)
REFERENCE = "P6-001-PHASE4-20261209-R7"
NEW_STATE = "phase4-execution-state-r7.json"
AMENDMENT = {
    "revision": 7,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "stateFilename": NEW_STATE,
    "failedOperation": "iam.create_policy_version",
    "failedErrorCode": "LimitExceeded",
    "cloudTrailEventId": "5f697dbb-49b7-4c9d-8c7b-548eb6d6d67d",
}
CHANGED = {
    "amend_phase4.py",
    "phase4_reconcile_r6.py",
    "phase4_reconcile_r4.py",
    "phase4/hosted-execution-boundary.policy.json",
    "test_phase4_consolidated_r6.py",
}
ADDED = {"phase4_reconcile_r7.py", "test_phase4_compact_r7.py"}


def compact(document):
    groups = {}
    for original in document["Statement"]:
        item = dict(original)
        item.pop("Sid", None)
        require("Action" in item and "NotAction" not in item, "compact_action_required")
        actions = item.pop("Action")
        key = canonical(item)
        if key not in groups:
            groups[key] = (item, [])
        for action in [actions] if isinstance(actions, str) else actions:
            if action not in groups[key][1]:
                groups[key][1].append(action)
    return {
        **document,
        "Statement": [
            {**item, "Action": actions[0] if len(actions) == 1 else actions}
            for item, actions in groups.values()
        ],
    }


def previous_manifest():
    import subprocess

    require(
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", OLD_HEAD, "origin/main"],
            cwd=ROOT,
            capture_output=True,
        ).returncode
        == 0,
        "previous_human_merge_required",
    )

    def blob(name):
        result = subprocess.run(
            ["git", "show", OLD_HEAD + ":" + name], cwd=ROOT, capture_output=True
        )
        require(result.returncode == 0, "previous_history_required")
        return result.stdout

    raw = blob(r6.r4.r1.MANIFEST_PATH)
    require(sha(raw) == OLD_HASH, "previous_manifest_binding")
    manifest = json.loads(raw)
    for name, digest in manifest["filesSha256"].items():
        require(sha(blob(name)) == digest, "previous_package_binding")
    return manifest


def verify_revision(manifest):
    if "amendmentR12" in manifest:
        from phase4_reconcile_r12 import verify_revision as verify_r12

        return verify_r12(manifest)
    if "amendmentR11" in manifest:
        from phase4_reconcile_r11 import verify_revision as verify_r11

        return verify_r11(manifest)
    if "amendmentR10" in manifest:
        from phase4_reconcile_r10 import verify_revision as verify_r10

        return verify_r10(manifest)
    if "amendmentR9" in manifest:
        from phase4_reconcile_r9 import verify_revision as verify_r9

        return verify_r9(manifest)
    if "amendmentR8" in manifest:
        from phase4_reconcile_r8 import verify_revision as verify_r8

        return verify_r8(manifest)
    old = previous_manifest()
    require(manifest.get("amendmentR7") == AMENDMENT, "r7_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR7"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {r6.r4.PREFIX + n for n in ADDED},
        "r7_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {r6.r4.PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    import subprocess

    old_policy = json.loads(
        subprocess.run(
            [
                "git",
                "show",
                OLD_HEAD + ":" + r6.r4.PREFIX + "phase4/hosted-execution-boundary.policy.json",
            ],
            cwd=ROOT,
            capture_output=True,
            check=True,
        ).stdout
    )
    require(
        json.loads((DIRECTORY / "phase4/hosted-execution-boundary.policy.json").read_bytes())
        == compact(old_policy),
        "exact_compaction_required",
    )
    return old


def freeze():
    manifest = previous_manifest()
    names = set(manifest["filesSha256"]) | {r6.r4.PREFIX + n for n in ADDED}
    require(
        names
        == {
            p.relative_to(ROOT).as_posix()
            for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
            if p.name != "operation.json"
        },
        "r7_file_scope",
    )
    manifest["filesSha256"] = {n: sha((ROOT / n).read_bytes()) for n in names}
    manifest["amendmentR7"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def failed_write_preflight(read, config, manifest):
    iam = read.client("iam", config=config)
    arn = manifest["prerequisites"]["hostedBoundaryArn"]
    expected = r6.baseline()["managed"][arn]
    meta = iam.get_policy(PolicyArn=arn)["Policy"]
    versions = r6.r4.r1.no_truncation(iam.list_policy_versions(PolicyArn=arn), "Versions")
    doc = iam.get_policy_version(PolicyArn=arn, VersionId=meta["DefaultVersionId"])[
        "PolicyVersion"
    ]["Document"]
    require(
        meta["DefaultVersionId"] == expected["defaultVersion"]
        and sorted(v["VersionId"] for v in versions) == expected["versions"]
        and sha(canonical(doc)) == expected["sha256"],
        "failed_write_boundary_changed",
    )
    identity = iam.get_role_policy(
        RoleName="MarathonPhotoDev-HostedExecution", PolicyName="P6Phase4TaskDefinitionRead"
    )["PolicyDocument"]
    expected_identity = json.loads(
        r6.old_blob(r6.r4.PREFIX + "phase4/hosted-execution-read.policy.json")
    )
    require(identity == expected_identity, "failed_write_identity_changed")
    found = []
    for page in (
        read.client("cloudtrail", config=config)
        .get_paginator("lookup_events")
        .paginate(
            LookupAttributes=[
                {"AttributeKey": "EventId", "AttributeValue": AMENDMENT["cloudTrailEventId"]}
            ]
        )
    ):
        found.extend(page["Events"])
    require(len(found) == 1, "failed_write_event_required")
    event = json.loads(found[0]["CloudTrailEvent"])
    require(
        event.get("eventSource") == "iam.amazonaws.com"
        and event.get("eventName") == "CreatePolicyVersion"
        and event.get("errorCode") == "LimitExceededException"
        and event.get("requestID") == "b8ff156a-63e1-4c68-8b6d-3636b4dc2b4e"
        and event.get("recipientAccountId") == "089296488629"
        and event.get("requestParameters", {}).get("policyArn") == arn,
        "failed_write_event_changed",
    )


def write_preflight(read, config, manifest, state):
    target = json.loads((DIRECTORY / "phase4/hosted-execution-boundary.policy.json").read_bytes())
    identity = json.loads((DIRECTORY / "phase4/hosted-execution-read.policy.json").read_bytes())
    require(len(canonical(target).decode()) <= 6144, "managed_policy_size")
    iam = read.client("iam", config=config)
    if not state.get("logsBoundaryAttempted"):
        versions = r6.r4.r1.no_truncation(
            iam.list_policy_versions(PolicyArn=manifest["prerequisites"]["hostedBoundaryArn"]),
            "Versions",
        )
        require(0 < len(versions) < 5, "policy_version_capacity")
    if not state.get("logsIdentityAttempted"):
        names = r6.r4.r1.no_truncation(
            iam.list_role_policies(RoleName="MarathonPhotoDev-HostedExecution"), "PolicyNames"
        )
        total = len(canonical(identity).decode())
        for name in names:
            if name != "P6Phase4TaskDefinitionRead":
                total += len(
                    canonical(
                        iam.get_role_policy(
                            RoleName="MarathonPhotoDev-HostedExecution", PolicyName=name
                        )["PolicyDocument"]
                    ).decode()
                )
        require(total <= 10240, "hosted_inline_aggregate_size")


def require_reconciled(manifest, path, state, record):
    if "amendmentR12" in manifest:
        from phase4_reconcile_r12 import require_reconciled as require_r12

        return require_r12(manifest, path, state, record)
    if "amendmentR11" in manifest:
        from phase4_reconcile_r11 import require_reconciled as require_r11

        return require_r11(manifest, path, state, record)
    if "amendmentR10" in manifest:
        from phase4_reconcile_r10 import require_reconciled as require_r10

        return require_r10(manifest, path, state, record)
    if "amendmentR9" in manifest:
        from phase4_reconcile_r9 import require_reconciled as require_r9

        return require_r9(manifest, path, state, record)
    state_name, reference = NEW_STATE, REFERENCE
    if "amendmentR8" in manifest:
        from phase4_reconcile_r8 import NEW_STATE as state_name
        from phase4_reconcile_r8 import REFERENCE as reference
        from phase4_reconcile_r8 import require_history

        require_history(manifest, state)
    require(manifest.get("amendmentR7") == AMENDMENT, "r7_amendment_binding")
    h = state.get("reconciliationR7", {})
    previous = h.get("previousJournal", {})
    require(
        h.get("previousJournalSha256") == OLD_JOURNAL
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL
        and h.get("previousApproval") == OLD_APPROVAL
        and h.get("approvedHead") == record["approvedHead"]
        and h.get("approvalReference") == record["reference"] == reference
        and h.get("failedWriteVerified") is True,
        "approved_r7_reconciliation_required",
    )
    for name in [
        "reconciliation",
        "reconciliationR2",
        "reconciliationR3",
        "reconciliationR4",
        "reconciliationR5",
        "reconciliationR6",
    ]:
        require(state.get(name) == previous["state"].get(name), "prior_history_changed")
    require(
        state.get("publicationAttempts") == previous["state"]["publicationAttempts"] == 2,
        "publication_budget_changed",
    )
    expected = ROOT / "infra/.tools" / state_name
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
    require(path.resolve() == expected.resolve(), "r7_state_path")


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
    from phase4_deploy import journal

    require(tools.resolve() == (ROOT / "infra/.tools").resolve(), "r7_journal_directory")
    target = tools / state_name
    require(not target.exists(), "r7_reconciliation_already_exists")
    paths = sorted(tools.glob("phase4-execution-state*.json")) + sorted(
        tools.glob("phase4-approval-r*.json")
    )
    raws = {p: p.read_bytes() for p in paths}
    source = tools / r6.NEW_STATE
    raw = raws[source]
    require(
        sha(raw) == OLD_JOURNAL
        and json.loads(raws[tools / "phase4-approval-r6.json"]) == OLD_APPROVAL,
        "r6_failure_binding",
    )
    state = journal(source, OLD_HASH, r6.r4.r1.journal_key(password, OLD_HASH))
    r6.require_reconciled(previous_manifest(), source, state, OLD_APPROVAL)
    require(
        state.get("completed") == ["prerequisites", "publish-api"]
        and state.get("dormantApplied") == r6.APPLIED
        and not state.get("attempting")
        and state.get("logsPermissionStarted") is True
        and state.get("logsBoundaryAttempted") is True
        and not state.get("logsIdentityAttempted")
        and not state.get("logsPermissionApplied")
        and not state.get("privateRuns")
        and not state.get("otpChallengeRequested")
        and not state.get("authorizedRecoveries")
        and state.get("failure")
        == {"errorCode": "LimitExceeded", "operation": "iam.create_policy_version"},
        "only_reviewed_r6_failure_recoverable",
    )
    require(record["reference"] == reference, "r7_approval_required")
    check(state)
    require(
        all(p.read_bytes() == raw for p, raw in raws.items()), "journals_changed_during_preflight"
    )
    state = copy.deepcopy(state)
    state["manifest"] = digest
    state["reconciliationR7"] = {
        "previousJournal": json.loads(raw),
        "previousJournalSha256": OLD_JOURNAL,
        "previousApproval": OLD_APPROVAL,
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "failedWriteVerified": True,
        "preservedFilesSha256": {p.name: sha(raw) for p, raw in raws.items()},
    }
    if amendment_history is not None:
        state["reconciliationR8"] = amendment_history
    # Only the proven failed, side-effect-free write is reauthorized in a NEW journal.
    state["logsPermissionStarted"] = False
    state["logsBoundaryAttempted"] = False
    r6.r4.r3.write_exclusive(target, state, password, digest)
    return state


def main():
    from phase4_contract import verify_package
    from phase4_deploy import journal, save
    from phase4_diagnostics import bind_failure_sink, set_stage

    set_stage("recovery")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--profile", default="marathon-dev")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prepare-journal", action="store_true")
    modes.add_argument("--apply-permission", action="store_true")
    args = parser.parse_args()
    file = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(file)
    verify_revision(manifest)
    if not (args.prepare_journal or args.apply_permission):
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(args.approval is not None, "r7_approval_required")
    manifest, digest, record = approval(file, args.approval)
    state_name, reference = NEW_STATE, REFERENCE
    if "amendmentR8" in manifest:
        from phase4_reconcile_r8 import NEW_STATE as state_name
        from phase4_reconcile_r8 import REFERENCE as reference
    require(record["reference"] == reference, "r7_approval_required")
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    tools = ROOT / "infra/.tools"
    if args.prepare_journal:

        def check(state):
            failed_write_preflight(read, config, manifest)
            r6.live_preflight(read, config, manifest, state)
            write_preflight(read, config, manifest, {"logsBoundaryAttempted": False})

        if "amendmentR8" in manifest:
            from phase4_reconcile_r8 import reconcile as reconcile_r8

            reconcile_r8(tools, password, digest, record, check)
        else:
            reconcile(tools, password, digest, record, check)
        print(
            json.dumps({"reconciled": True, "awsMutations": 0, "existingJournalsPreserved": True})
        )
    else:
        path = tools / state_name
        key = r6.r4.r1.journal_key(password, digest)
        state = journal(path, digest, key)
        require_reconciled(manifest, path, state, record)

        def failure(report):
            state["failure"] = report
            save(path, state, key)

        bind_failure_sink(failure)
        r6.apply_permission(read, config, manifest, state, path, key)
        print(json.dumps({"logsPermissionApplied": True}))


if __name__ == "__main__":
    safe_main(main)
