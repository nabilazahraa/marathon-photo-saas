"""R9: exact ECS Exec condition operator and the missing final dormant grant only.

R8 stopped in the dormant stage after all six stack updates and API task revision 4
registration, inside the temporary operator policy validation and before its final
task-specific write. R9 corrects only the PrivateTaskRun condition operator, then
authenticates the exact failed R8 journal into a NEW journal and completes the dormant
stage by installing and reading back that one grant. It never updates a stack,
publishes an image, registers a task definition or replays prerequisites.
"""

import argparse
import copy
import json
import subprocess
from pathlib import Path

import phase4_reconcile_r7 as r7
from phase4_contract import DIRECTORY, ROOT, approval, canonical, require, safe_main, session, sha

OLD_HEAD = "a8f417b250553aced8b2323a93b2e0b5be04f4a4"
OLD_HASH = "e80f1c7570d182419cb47ae3e3e2eaa6c4d8775c985c6b0568da4da6049ed6a5"
OLD_JOURNAL = "b43d24ae1eb30828b7c3bcd452a40cbf4c325cb3a065e8e6dbcb47f039a50d0f"
OLD_APPROVAL_HASH = "db31f24250807f742216a6e726870749818e468362f9296c60cc24112df01640"
OLD_APPROVAL = dict(
    reference="P6-001-PHASE4-20261209-R8",
    approvedBy="Shaheer Tariq",
    approvedHead=OLD_HEAD,
    manifestSha256=OLD_HASH,
    gate="production_aws",
)
OLD_STATE = "phase4-execution-state-r8.json"
REFERENCE = "P6-001-PHASE4-20261209-R9"
NEW_STATE = "phase4-execution-state-r9.json"
TASK = "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:4"
CLUSTER = "arn:aws:ecs:us-east-1:089296488629:cluster/marathon-photo-dev"
FAILURE = {
    "errorCode": "LocalValueError",
    "guard": "unresolved_policy_validation_finding",
    "operation": "stage.dormant",
}
APPLIED = [
    "SecurityFoundation",
    "Application",
    "HostedSecurity",
    "Ses",
    "HostedRuntime",
    "HostedWebSessions",
]
TEMPLATE = "phase4/operator.policy.template.json"
AMENDMENT = {
    "revision": 9,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousApprovalSha256": OLD_APPROVAL_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "stateFilename": NEW_STATE,
    "failedOperation": FAILURE["operation"],
    "failedGuard": FAILURE["guard"],
    "apiTaskArn": TASK,
    "correction": {
        "policy": TEMPLATE,
        "sid": "PrivateTaskRun",
        "conditionKey": "ecs:enable-execute-command",
        "fromOperator": "Bool",
        "toOperator": "StringEquals",
    },
}
CHANGED = {
    "amend_phase4.py",
    "phase4_reconcile_r7.py",
    TEMPLATE,
    "test_phase4_bootstrap_r4.py",
    "test_phase4_launchers.py",
}
ADDED = {"phase4_reconcile_r9.py", "test_phase4_private_task_r9.py"}
PREFIX = "infra/operations/p6-001/"
CORRECTED = (
    "{"
    '"ArnEquals":{"ecs:cluster":"' + CLUSTER + '"},'
    '"StringEquals":{"aws:RequestedRegion":"us-east-1","ecs:enable-execute-command":"false"}'
    "}"
)


def correct(document):
    """Move only the ECS Exec key from Bool to the existing StringEquals map."""
    document = copy.deepcopy(document)
    matches = [s for s in document["Statement"] if s.get("Sid") == "PrivateTaskRun"]
    require(len(matches) == 1, "private_task_run_statement")
    statement = matches[0]
    require(
        statement["Condition"]
        == {
            "ArnEquals": {"ecs:cluster": CLUSTER},
            "Bool": {"ecs:enable-execute-command": "false"},
            "StringEquals": {"aws:RequestedRegion": "us-east-1"},
        }
        and statement["Action"] == "ecs:RunTask"
        and statement["Effect"] == "Allow"
        and statement["Resource"] == {"Ref": "Phase4ApiTaskArn"},
        "private_task_run_baseline",
    )
    statement["Condition"] = json.loads(CORRECTED)
    return document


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


def r7_dispatch():
    """R8's R7 module plus exactly the two R9 dispatch insertions."""
    source = blob(PREFIX + "phase4_reconcile_r7.py")
    for anchor, name in [
        (b"def verify_revision(manifest):\n", b"verify_revision"),
        (b"def require_reconciled(manifest, path, state, record):\n", b"require_reconciled"),
    ]:
        require(source.count(anchor) == 1, "r7_dispatch_anchor")
        alias = b"verify_r9" if name == b"verify_revision" else b"require_r9"
        call = b"(manifest)" if name == b"verify_revision" else b"(manifest, path, state, record)"
        source = source.replace(
            anchor,
            anchor
            + b'    if "amendmentR9" in manifest:\n'
            + b"        from phase4_reconcile_r9 import "
            + name
            + b" as "
            + alias
            + b"\n\n        return "
            + alias
            + call
            + b"\n",
        )
    return source


def verify_revision(manifest):
    old = previous_manifest()
    require(manifest.get("amendmentR9") == AMENDMENT, "r9_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR9"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {PREFIX + n for n in ADDED},
        "r9_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    require(
        (DIRECTORY / "phase4_reconcile_r7.py").read_bytes() == r7_dispatch(),
        "only_exact_r7_dispatch_allowed",
    )
    expected = canonical(correct(json.loads(blob(PREFIX + TEMPLATE)))) + b"\n"
    require(
        (DIRECTORY / TEMPLATE).read_bytes() == expected
        and manifest["filesSha256"][PREFIX + TEMPLATE] == sha(expected),
        "only_exact_operator_condition_correction",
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
        "r9_file_scope",
    )
    manifest["filesSha256"] = {n: sha((ROOT / n).read_bytes()) for n in names}
    manifest["amendmentR9"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def without_r9(manifest):
    return {k: v for k, v in manifest.items() if k != "amendmentR9"}


def require_reconciled(manifest, path, state, record):
    require(manifest.get("amendmentR9") == AMENDMENT, "r9_amendment_binding")
    h = state.get("reconciliationR9", {})
    previous = h.get("previousJournal", {})
    require(
        h.get("previousJournalSha256") == OLD_JOURNAL
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL
        and h.get("previousApproval") == OLD_APPROVAL
        and h.get("previousApprovalSha256") == OLD_APPROVAL_HASH
        and h.get("approvedHead") == record["approvedHead"]
        and h.get("approvalReference") == record["reference"] == REFERENCE
        and h.get("failedGrantNotApplied") is True,
        "approved_r9_reconciliation_required",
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
    ]:
        require(state.get(name) == old.get(name), "prior_history_changed")
    require(
        state.get("publicationAttempts") == old["publicationAttempts"] == 2
        and state.get("apiTaskArn") == old["apiTaskArn"] == TASK
        and state.get("dormantApplied") == old["dormantApplied"] == APPLIED,
        "r9_checkpoint_changed",
    )
    # The embedded R8 checkpoint still satisfies every R8/R7 binding under its own approval.
    r7.require_reconciled(
        without_r9(manifest), ROOT / "infra/.tools" / OLD_STATE, old, OLD_APPROVAL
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
    require(path.resolve() == expected.resolve(), "r9_state_path")


def grant(manifest, sender):
    from phase4_deploy import policy

    return policy(manifest, sender, TASK)


def live_preflight(read, config, manifest, state, sender, *, granted=False):
    """Read-only exact checkpoint: six stacks, revision 4, rollback service, one grant."""
    from phase4_deploy import (
        IMAGE,
        POLICY,
        complete_iam,
        dormant_pending,
        pipeline,
        policy,
        validate_policies,
    )

    require(
        state.get("apiTaskArn") == TASK and state.get("dormantApplied") == APPLIED,
        "r9_checkpoint_changed",
    )
    cf = read.client("cloudformation", config=config)
    require(dormant_pending(cf, manifest, state, sender) == [], "r9_stack_checkpoint")
    resources = cf.list_stack_resources(StackName=manifest["stacks"]["HostedRuntime"]["id"])[
        "StackResourceSummaries"
    ]
    require(
        [r["PhysicalResourceId"] for r in resources if r["LogicalResourceId"] == "ApiTask"]
        == [TASK],
        "r9_registered_task_changed",
    )
    ecs = read.client("ecs", config=config)
    definition = ecs.describe_task_definition(taskDefinition=TASK)["taskDefinition"]
    require(
        definition["taskDefinitionArn"] == TASK
        and definition["status"] == "ACTIVE"
        and definition["containerDefinitions"][0]["image"].endswith("@" + IMAGE),
        "registered_api_image",
    )
    services = ecs.describe_services(cluster=CLUSTER, services=["marathon-photo-dev-api"])
    require(
        not services.get("failures")
        and len(services["services"]) == 1
        and services["services"][0]["taskDefinition"] == manifest["rollback"]["apiTaskArn"],
        "dormant_service_moved",
    )
    ses = read.client("sesv2", config=config).get_configuration_set(
        ConfigurationSetName="marathon-photo-dev-login"
    )
    require(ses["SendingOptions"]["SendingEnabled"] is False, "ses_sending_must_remain_disabled")
    iam = read.client("iam", config=config)
    role = "MarathonPhotoDevDeploymentOperator"
    names = complete_iam(iam.list_role_policies(RoleName=role), "PolicyNames")
    require(
        set(names) == set(manifest["prerequisites"]["existingOperatorPolicies"]) | {POLICY},
        "unexpected_operator_policy",
    )
    require(
        not complete_iam(iam.list_attached_role_policies(RoleName=role), "AttachedPolicies"),
        "unexpected_operator_attachment",
    )
    size = 0
    for name, expected in manifest["prerequisites"]["existingOperatorPolicies"].items():
        doc = iam.get_role_policy(RoleName=role, PolicyName=name)["PolicyDocument"]
        require(sha(canonical(doc)) == expected, "operator_policy_baseline")
        size += len(canonical(doc))
    target = grant(manifest, sender)
    require(size + len(canonical(target)) <= 10240, "operator_aggregate_policy_size")
    present = iam.get_role_policy(RoleName=role, PolicyName=POLICY)["PolicyDocument"]
    expected = target if granted else policy(manifest, sender)
    require(canonical(present) == canonical(expected), "r9_operator_grant_state")
    validate_policies(read, config, manifest, sender, TASK)
    pipeline(read, config, manifest)


def authenticate(raw, password):
    """Authenticate the exact bytes already hashed; never re-read the file."""
    import hmac

    wrapper = json.loads(raw)
    key = r7.r6.r4.r1.journal_key(password, OLD_HASH)
    require(
        set(wrapper) == {"state", "mac"}
        and hmac.compare_digest(
            hmac.digest(key, canonical(wrapper["state"]), "sha256").hex(), wrapper["mac"]
        )
        and wrapper["state"]["manifest"] == OLD_HASH,
        "execution_journal_binding",
    )
    return wrapper["state"]


def reconcile(tools, password, digest, record, check):
    require(tools.resolve() == (ROOT / "infra/.tools").resolve(), "r9_journal_directory")
    target = tools / NEW_STATE
    require(not target.exists(), "r9_reconciliation_already_exists")
    require(record["reference"] == REFERENCE, "r9_approval_required")
    paths = sorted(tools.glob("phase4-execution-state*.json")) + sorted(
        tools.glob("phase4-approval*.json")
    )
    raws = {p: p.read_bytes() for p in paths}
    source = tools / OLD_STATE
    approval_raw = raws.get(tools / "phase4-approval-r8.json", b"")
    require(
        sha(raws.get(source, b"")) == OLD_JOURNAL
        and sha(approval_raw) == OLD_APPROVAL_HASH
        and json.loads(approval_raw) == OLD_APPROVAL,
        "r8_failure_binding",
    )
    state = authenticate(raws[source], password)
    # The R8 checkpoint is checked against the R8 manifest from Git, not the R9 one.
    r7.require_reconciled(previous_manifest(), source, state, OLD_APPROVAL)
    require(
        state.get("completed") == ["prerequisites", "publish-api"]
        and state.get("dormantApplied") == APPLIED
        and state.get("apiTaskArn") == TASK
        and state.get("attempting") == "dormant"
        and state.get("failure") == FAILURE
        and state.get("logsPermissionApplied") is True
        and state.get("bootstrapPermissionApplied") is True
        and state.get("publicationAttempts") == 2
        and not state.get("privateRuns")
        and not state.get("otpChallengeRequested")
        and not state.get("authorizedRecoveries")
        and not state.get("recoveryRestriction")
        and "reconciliationR9" not in state,
        "only_reviewed_r8_dormant_failure_recoverable",
    )
    check(state)
    require(
        all(p.read_bytes() == raw for p, raw in raws.items()), "journals_changed_during_preflight"
    )
    state = copy.deepcopy(state)
    state["manifest"] = digest
    state["reconciliationR9"] = {
        "previousJournal": json.loads(raws[source]),
        "previousJournalSha256": OLD_JOURNAL,
        "previousApproval": OLD_APPROVAL,
        "previousApprovalSha256": OLD_APPROVAL_HASH,
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "failedGrantNotApplied": True,
        "preservedFilesSha256": {p.name: sha(raw) for p, raw in raws.items()},
    }
    # attempting/failure stay exactly as R8 left them: only --complete-dormant may finish it.
    r7.r6.r4.r3.write_exclusive(target, state, password, digest)
    return state


def complete_dormant(read, config, manifest, state, path, key, sender):
    """Write the single final grant once; an ambiguous outcome permits readback only."""
    from phase4_deploy import install, save

    require(
        state.get("completed") == ["prerequisites", "publish-api"]
        and state.get("attempting") == "dormant",
        "r9_dormant_completion_state",
    )
    if not state.get("r9FinalGrantAttempted"):
        require(state.get("failure") == FAILURE, "r9_dormant_completion_state")
        live_preflight(read, config, manifest, state, sender)
        state["r9FinalGrantAttempted"] = True
        save(path, state, key)
        install(read, config, manifest, sender, TASK)
    live_preflight(read, config, manifest, state, sender, granted=True)
    state["completed"].append("dormant")
    state.pop("attempting", None)
    state.pop("failure", None)
    state.pop("r9Failure", None)
    save(path, state, key)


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
    modes.add_argument("--complete-dormant", action="store_true")
    args = parser.parse_args()
    file = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(file)
    verify_revision(manifest)
    if not (args.prepare_journal or args.complete_dormant):
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(args.approval is not None, "r9_approval_required")
    manifest, digest, record = approval(file, args.approval)
    require(record["reference"] == REFERENCE, "r9_approval_required")
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
    tools = ROOT / "infra/.tools"
    if args.prepare_journal:
        reconcile(
            tools,
            password,
            digest,
            record,
            lambda state: live_preflight(read, config, manifest, state, sender),
        )
        print(
            json.dumps({"reconciled": True, "awsMutations": 0, "existingJournalsPreserved": True})
        )
        return
    path = tools / NEW_STATE
    key = r7.r6.r4.r1.journal_key(password, digest)
    require(path.exists(), "r9_journal_required")
    state = journal(path, digest, key)
    require_reconciled(manifest, path, state, record)

    def failure(report):
        state["r9Failure"] = report
        save(path, state, key)

    bind_failure_sink(failure)
    complete_dormant(read, config, manifest, state, path, key, sender)
    print(json.dumps({"stageCompleted": "dormant", "manifestSha256": digest}))


if __name__ == "__main__":
    safe_main(main)
