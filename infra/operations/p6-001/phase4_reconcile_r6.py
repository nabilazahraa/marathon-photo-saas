"""Consolidated, exact-state dormant recovery. No automatic deployment retry."""

import argparse
import copy
import json
import subprocess
from pathlib import Path

import phase4_reconcile_r4 as r4
import phase4_reconcile_r5 as r5
from phase4_contract import DIRECTORY, ROOT, approval, canonical, require, safe_main, session, sha

OLD_HEAD = "96e25346f9925e782b51a4ce0f4412f3c6671822"
OLD_HASH = "d71020bea8edbe8343a3f5b6325f362f863c825e69e371129e3518733f981770"
OLD_JOURNAL = "2719a332d3120afe65c4e7eb5ddf0e99ef2f4354620664253c32064f5a9d7044"
OLD_APPROVAL = dict(
    reference=r5.REFERENCE,
    approvedBy="Shaheer Tariq",
    approvedHead=OLD_HEAD,
    manifestSha256=OLD_HASH,
    gate="production_aws",
)
REFERENCE = "P6-001-PHASE4-20261209-R6"
NEW_STATE = "phase4-execution-state-r6.json"
APPLIED = ["SecurityFoundation", "Application", "HostedSecurity", "Ses"]
LOGS = [
    {
        "Sid": "Phase4LogMetadata",
        "Effect": "Allow",
        "Action": [
            "logs:DescribeLogGroups",
            "logs:DescribeResourcePolicies",
            "logs:DescribeIndexPolicies",
        ],
        "Resource": "*",
        "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}},
    },
    {
        "Sid": "Phase4ExistingLogRead",
        "Effect": "Allow",
        "Action": ["logs:GetDataProtectionPolicy"],
        "Resource": [
            "arn:aws:logs:us-east-1:089296488629:log-group:MarathonPhotoDev-HostedRuntime-v1",
            "arn:aws:logs:us-east-1:089296488629:log-group:MarathonPhotoDev-HostedRuntime-v1:*",
        ],
        "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}},
    },
    {
        "Sid": "Phase4ServiceDeploymentList",
        "Effect": "Allow",
        "Action": "ecs:ListServiceDeployments",
        "Resource": (
            "arn:aws:ecs:us-east-1:089296488629:service/marathon-photo-dev/marathon-photo-dev-api"
        ),
        "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}},
    },
    {
        "Sid": "Phase4ServiceDeploymentLifecycle",
        "Effect": "Allow",
        "Action": ["ecs:DescribeServiceDeployments", "ecs:StopServiceDeployment"],
        "Resource": (
            "arn:aws:ecs:us-east-1:089296488629:service-deployment/"
            "marathon-photo-dev/marathon-photo-dev-api/*"
        ),
        "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}},
    },
    {
        "Sid": "Phase4TaskDefinitionRollback",
        "Effect": "Allow",
        "Action": "ecs:DeregisterTaskDefinition",
        "Resource": "*",
        "Condition": {"StringEquals": {"aws:RequestedRegion": "us-east-1"}},
    },
]
AMENDMENT = {
    "revision": 6,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "stateFilename": NEW_STATE,
    "verifiedAppliedStacks": APPLIED,
    "resumeStack": "HostedRuntime",
    "permission": LOGS,
    "futureRecovery": ["retry-dormant", "rollback-only"],
}
CHANGED = {
    "amend_phase4.py",
    "phase4_reconcile_r4.py",
    "phase4_reconcile_r3.py",
    "phase4_deploy.py",
    "phase4_launch.py",
    "phase4_reconcile.py",
    "phase4/hosted-execution-read.policy.json",
    "phase4/hosted-execution-boundary.policy.json",
}
ADDED = {
    "phase4_reconcile_r6.py",
    "test_phase4_consolidated_r6.py",
    "phase4/recovery-r6-baseline.json",
}


def old_blob(name):
    result = subprocess.run(["git", "show", OLD_HEAD + ":" + name], cwd=ROOT, capture_output=True)
    require(result.returncode == 0, "previous_history_required")
    return result.stdout


def previous_manifest():
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", OLD_HEAD, "origin/main"],
        cwd=ROOT,
        capture_output=True,
    )
    require(result.returncode == 0, "previous_human_merge_required")
    raw = old_blob(r4.r1.MANIFEST_PATH)
    require(sha(raw) == OLD_HASH, "previous_manifest_binding")
    old = json.loads(raw)
    for name, digest in old["filesSha256"].items():
        require(sha(old_blob(name)) == digest, "previous_package_binding")
    return old


def verify_revision(manifest):
    old = previous_manifest()
    require(manifest.get("amendmentR6") == AMENDMENT, "r6_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR6"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {r4.PREFIX + n for n in ADDED},
        "r6_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {r4.PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    for name in ["hosted-execution-read.policy.json", "hosted-execution-boundary.policy.json"]:
        expected = json.loads(old_blob(r4.PREFIX + "phase4/" + name))
        expected["Statement"].extend(LOGS)
        require(
            json.loads((DIRECTORY / "phase4" / name).read_bytes()) == expected,
            "only_regional_logs_metadata_allowed",
        )
    return old


def freeze():
    manifest = previous_manifest()
    names = set(manifest["filesSha256"]) | {r4.PREFIX + n for n in ADDED}
    require(
        names
        == {
            p.relative_to(ROOT).as_posix()
            for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
            if p.name != "operation.json"
        },
        "r6_file_scope",
    )
    manifest["filesSha256"] = {n: sha((ROOT / n).read_bytes()) for n in names}
    manifest["amendmentR6"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def require_reconciled(manifest, path, state, record):
    require(manifest.get("amendmentR6") == AMENDMENT, "r6_amendment_binding")
    h = state.get("reconciliationR6", {})
    previous = h.get("previousJournal", {})
    require(
        h.get("previousJournalSha256") == OLD_JOURNAL
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL
        and h.get("previousApproval") == OLD_APPROVAL
        and h.get("approvedHead") == record["approvedHead"]
        and h.get("approvalReference") == record["reference"] == REFERENCE
        and h.get("readOnlyPreflightsPassed") is True,
        "approved_r6_reconciliation_required",
    )
    for name in [
        "reconciliation",
        "reconciliationR2",
        "reconciliationR3",
        "reconciliationR4",
        "reconciliationR5",
    ]:
        require(state.get(name) == previous["state"].get(name), "prior_history_changed")
    require(state.get("publicationAttempts") == 2, "publication_budget_changed")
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
    require(path.resolve() == expected.resolve(), "r6_state_path")


def baseline():
    return json.loads((DIRECTORY / "phase4/recovery-r6-baseline.json").read_bytes())


def live_preflight(read, config, manifest, state, *, permission_applied=False):
    from phase4_deploy import dormant_pending, resolved_policies, sender_settings

    b = baseline()
    if permission_applied:
        b["roles"]["MarathonPhotoDev-HostedExecution"]["inline"]["P6Phase4TaskDefinitionRead"] = (
            sha(
                canonical(
                    json.loads(
                        (DIRECTORY / "phase4/hosted-execution-read.policy.json").read_bytes()
                    )
                )
            )
        )
        arn = manifest["prerequisites"]["hostedBoundaryArn"]
        iam = read.client("iam", config=config)
        meta = iam.get_policy(PolicyArn=arn)["Policy"]
        versions = r4.r1.no_truncation(iam.list_policy_versions(PolicyArn=arn), "Versions")
        before = b["managed"][arn]
        require(
            len(versions) == len(before["versions"]) + 1
            and set(before["versions"]) < {v["VersionId"] for v in versions}
            and meta["DefaultVersionId"] not in before["versions"],
            "logs_boundary_transition",
        )
        b["managed"][arn] = {
            "versions": sorted(v["VersionId"] for v in versions),
            "defaultVersion": meta["DefaultVersionId"],
            "sha256": sha(
                canonical(
                    json.loads(
                        (DIRECTORY / "phase4/hosted-execution-boundary.policy.json").read_bytes()
                    )
                )
            ),
        }
    cf = read.client("cloudformation", config=config)
    runtime = cf.describe_stacks(StackName=manifest["stacks"]["HostedRuntime"]["id"])["Stacks"][0]
    require(not runtime.get("RetainExceptOnCreate", False), "retained_task_cleanup_changed")
    applied = state.get("dormantApplied", [])
    require(applied == APPLIED, "r6_applied_stacks_changed")
    r4.r1.live_preflights(
        read, config, manifest, baseline=b, applied=applied, rolled_back={"HostedRuntime"}
    )
    sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
    require(
        dormant_pending(read.client("cloudformation", config=config), manifest, state, sender)
        == ["HostedRuntime", "HostedWebSessions"],
        "r6_resume_stack_changed",
    )
    # Compare progressed managed documents to the approved candidates as well as frozen hashes.
    docs = resolved_policies(read, config, manifest, sender)
    for suffix, doc in [("RuntimeBoundary", docs[3]), ("TaskExecutionBoundary", docs[5])]:
        arn = "arn:aws:iam::089296488629:policy/marathon-photo/dev/" + suffix
        require(
            b["managed"][arn]["sha256"] == sha(canonical(doc)),
            "progressed_candidate_policy_changed",
        )
    ecr = read.client("ecr", config=config)
    result = ecr.batch_get_image(
        repositoryName="marathon-photo-dev-api",
        imageIds=[{"imageDigest": __import__("phase4_contract").IMAGE}],
    )
    require(
        not result.get("failures") and len(result.get("images", [])) == 1,
        "completed_publication_changed",
    )


def reconcile(tools, password, digest, record, check):
    from phase4_deploy import journal

    require(tools.resolve() == (ROOT / "infra/.tools").resolve(), "r6_journal_directory")
    target = tools / NEW_STATE
    require(not target.exists(), "r6_reconciliation_already_exists")
    paths = [
        tools / n
        for n in [
            "phase4-execution-state.json",
            r4.r1.NEW_STATE,
            r4.r3.r2.NEW_STATE,
            r4.r3.NEW_STATE,
            r5.NEW_STATE,
            "phase4-approval-r4.json",
            "phase4-approval-r5.json",
        ]
    ]
    raws = [p.read_bytes() for p in paths]
    require(not (tools / r4.NEW_STATE).exists(), "unexpected_r4_continuation")
    require(
        sha(raws[4]) == OLD_JOURNAL and json.loads(raws[-1]) == OLD_APPROVAL, "r5_source_binding"
    )
    state = journal(paths[4], OLD_HASH, r4.r1.journal_key(password, OLD_HASH))
    r4.require_reconciled(previous_manifest(), paths[4], state, OLD_APPROVAL)
    require(
        state.get("completed") == ["prerequisites", "publish-api"]
        and state.get("attempting") == "dormant"
        and state.get("dormantApplied") == APPLIED
        and state.get("bootstrapPermissionApplied") is True
        and not state.get("privateRuns")
        and not state.get("otpChallengeRequested")
        and not state.get("authorizedRecoveries"),
        "only_reviewed_r5_failure_recoverable",
    )
    require(record["reference"] == REFERENCE, "r6_approval_required")
    check(state)
    require(
        [p.read_bytes() for p in paths] == raws and not (tools / r4.NEW_STATE).exists(),
        "journals_changed_during_preflight",
    )
    state = copy.deepcopy(state)
    state["manifest"] = digest
    state.pop("attempting")
    state["reconciliationR6"] = {
        "previousJournal": json.loads(raws[4]),
        "previousJournalSha256": OLD_JOURNAL,
        "previousApproval": json.loads(raws[-1]),
        "preservedFilesSha256": {p.name: sha(raw) for p, raw in zip(paths, raws, strict=True)},
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "readOnlyPreflightsPassed": True,
    }
    r4.r3.write_exclusive(target, state, password, digest)
    return state


def apply_permission(read, config, manifest, state, path, key):
    from phase4_deploy import save, sender_settings, validate_policies

    require(
        state["completed"] == ["prerequisites", "publish-api"]
        and state.get("dormantApplied") == APPLIED
        and not state.get("attempting")
        and not state.get("recoveryRestriction"),
        "logs_permission_stage",
    )
    iam = read.client("iam", config=config)
    role = "MarathonPhotoDev-HostedExecution"
    arn = manifest["prerequisites"]["hostedBoundaryArn"]
    target = json.loads((DIRECTORY / "phase4/hosted-execution-boundary.policy.json").read_bytes())
    identity = json.loads((DIRECTORY / "phase4/hosted-execution-read.policy.json").read_bytes())
    if "amendmentR7" in manifest:
        from phase4_reconcile_r7 import write_preflight

        write_preflight(read, config, manifest, state)
    # Each mutation has a durable attempted flag; ambiguous results permit readback only.
    if not state.get("logsPermissionStarted"):
        live_preflight(read, config, manifest, state)
        sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
        validate_policies(read, config, manifest, sender)
        require(len(baseline()["managed"][arn]["versions"]) < 5, "policy_version_capacity")
        state["logsPermissionStarted"] = True
        save(path, state, key)
    if not state.get("logsBoundaryAttempted"):
        state["logsBoundaryAttempted"] = True
        save(path, state, key)
        iam.create_policy_version(
            PolicyArn=arn, PolicyDocument=canonical(target).decode(), SetAsDefault=True
        )
    meta = iam.get_policy(PolicyArn=arn)["Policy"]
    actual = iam.get_policy_version(PolicyArn=arn, VersionId=meta["DefaultVersionId"])[
        "PolicyVersion"
    ]["Document"]
    require(actual == target, "logs_boundary_readback")
    if "amendmentR7" in manifest:
        write_preflight(read, config, manifest, state)
    if not state.get("logsIdentityAttempted"):
        state["logsIdentityAttempted"] = True
        save(path, state, key)
        iam.put_role_policy(
            RoleName=role,
            PolicyName="P6Phase4TaskDefinitionRead",
            PolicyDocument=canonical(identity).decode(),
        )
    actual = iam.get_role_policy(RoleName=role, PolicyName="P6Phase4TaskDefinitionRead")[
        "PolicyDocument"
    ]
    require(actual == identity, "logs_identity_readback")
    live_preflight(read, config, manifest, state, permission_applied=True)
    state["logsPermissionApplied"] = True
    save(path, state, key)


def main():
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
    from phase4_contract import verify_package

    file = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(file)
    verify_revision(manifest)
    if not (args.prepare_journal or args.apply_permission):
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(args.approval is not None, "r6_approval_required")
    manifest, digest, record = approval(file, args.approval)
    require(record["reference"] == REFERENCE, "r6_approval_required")
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    tools = ROOT / "infra/.tools"
    if args.prepare_journal:
        reconcile(
            tools,
            password,
            digest,
            record,
            lambda state: live_preflight(read, config, manifest, state),
        )
        print(
            json.dumps({"reconciled": True, "awsMutations": 0, "existingJournalsPreserved": True})
        )
    else:
        path = tools / NEW_STATE
        key = r4.r1.journal_key(password, digest)
        state = journal(path, digest, key)
        require_reconciled(manifest, path, state, record)

        def failure(report):
            state["failure"] = report
            save(path, state, key)

        bind_failure_sink(failure)
        apply_permission(read, config, manifest, state, path, key)
        print(json.dumps({"logsPermissionApplied": True}))


if __name__ == "__main__":
    safe_main(main)
