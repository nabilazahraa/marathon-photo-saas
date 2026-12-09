"""R12: record the verified R11 migration and keep stage credentials alive; no retry.

Under R11 the migrate stage assumed the operator role, launched exactly one private
migration task (rev 4) and that task exited 0 with the launcher's own all-true completion
record. The launcher then aborted before recording it: a mandatory botocore refresh of
the 15-minute aws-login base credentials fell inside metadata()'s >600 s check, which the
CLI only renews near five minutes. R12 authenticates the exact failed R11 journal into a
NEW journal that records migrate as completed, bound to that evidence, with no second
migration. By two exact patches it also lets a stage keep its current, still-valid base
credentials between 600 s and a 120 s floor instead of aborting (every adopted credential
still passes the >600 s check), and reuses the stage's checked base session for the
operator role instead of a second export mid-stage.
"""

import argparse
import copy
import hmac
import json
import subprocess
from datetime import datetime
from pathlib import Path

import phase4_reconcile_r11 as r11
from phase4_contract import DIRECTORY, ROOT, approval, canonical, require, safe_main, session, sha

OLD_HEAD = "ae9be5f939c239ddd0a47f6ce687c8f972d3ec3c"
OLD_HASH = "0197908da80fe43b86495d278a8ec2868820e42e5e83817994331520e9f33b4b"
OLD_JOURNAL = "44032975a0f6b4a10c89538d0bab0dcd7515568bf43a4f366a4c21aa8a1c81e2"
OLD_APPROVAL_HASH = "c6fd573cd720b439906ebbe1dd62860fbc0acc8eaa729331a46b59e3ba88c075"
OLD_APPROVAL = dict(
    manifestSha256=OLD_HASH,
    reference=r11.REFERENCE,
    approvedBy="nabilazahraa",
    approvedHead=OLD_HEAD,
    gate="production_aws",
)
OLD_STATE = r11.NEW_STATE
REFERENCE = "P6-001-PHASE4-20261209-R12"
NEW_STATE = "phase4-execution-state-r12.json"
FAILURE = {
    "errorCode": "LocalValueError",
    "guard": "fresh_private_credentials_required",
    "operation": "credentials.export",
}
TASK = "arn:aws:ecs:us-east-1:089296488629:task/marathon-photo-dev/12d1c69fe9944975b198774435cf75d8"
TASK_DEFINITION = r11.r10.r9.TASK
STREAM = "runtime/api/12d1c69fe9944975b198774435cf75d8"
LOG_GROUP = "MarathonPhotoDev-HostedRuntime-v1"
COMPLETION = {
    "authority_restored": True,
    "catalog_verified": True,
    "cleanup_completed": True,
    "migration_committed": True,
    "phase4PrivateCompleted": True,
    "setup_committed": True,
    "temporary_login_disabled": True,
}
RUN_EVENT = {
    "eventId": "c4c16db9-4316-4edd-a085-7cda26a03d52",
    "requestID": "7b918626-22e8-4dd5-b709-f5e941463a1c",
    "eventTime": "2026-12-09T10:19:12Z",
    "startedBy": "P6Phase4082254daeb7656d0",
}
OPERATOR_SESSION = (
    "arn:aws:sts::089296488629:assumed-role/MarathonPhotoDevDeploymentOperator/P6Phase4Approved"
)
CHECKPOINT = "2026-12-09T04:30:00Z"
AMENDMENT = {
    "revision": 12,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousApprovalSha256": OLD_APPROVAL_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "stateFilename": NEW_STATE,
    "recordedStage": "migrate",
    "privateTaskArn": TASK,
    "taskDefinitionArn": TASK_DEFINITION,
    "observedExitCode": 0,
    "completionRecord": COMPLETION,
    "runTaskEvent": RUN_EVENT,
    "baseMandatoryRefreshSeconds": 120,
    "freshCredentialSeconds": 600,
}
CHANGED = {
    "amend_phase4.py",
    "phase4_contract.py",
    "phase4_credentials.py",
    "phase4_deploy.py",
    "phase4_reconcile_r7.py",
    "test_phase4_release_r3.py",
    "test_phase4_trust_readback_r11.py",
}
ADDED = {"phase4_reconcile_r12.py", "test_phase4_migrate_record_r12.py"}
PREFIX = r11.PREFIX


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


def replace_exact(source, pairs):
    for old, new in pairs:
        require(source.count(old) == 1, "exact_patch_anchor")
        source = source.replace(old, new)
    return source


SESSION_BLOCK = b"""
    def renew():
        value, renewed = export()
        # One stage keeps one caller: a mid-stage login as anyone else is never adopted.
        require(renewed["Arn"] == identity["Arn"], "credential_identity_changed")
        return value

    # Every adopted credential still passes metadata()'s >600 s check. Between 600 s and this
    # mandatory floor a failed refresh keeps the current, still-valid credentials (botocore's
    # advisory refresh) instead of aborting a running stage; aws login renews well before it.
    floor = None if operator_only else BASE_MANDATORY_REFRESH
    return DiagnosticSession(refreshing(renew, initial, floor)), config, identity
"""
CREDENTIAL_PAIRS = [
    (
        b"from phase4_diagnostics import DiagnosticSession, operation\n\n\n",
        b"from phase4_diagnostics import DiagnosticSession, operation\n\n"
        b"BASE_MANDATORY_REFRESH = 120\n\n\n",
    ),
    (
        b"def refreshing(refresh, initial):\n",
        b"def refreshing(refresh, initial, mandatory=None):\n",
    ),
    (
        b'        metadata=initial, refresh_using=refresh, method="phase4-private"\n    )\n',
        b"        metadata=initial,\n"
        b"        refresh_using=refresh,\n"
        b'        method="phase4-private",\n'
        b"        mandatory_timeout=mandatory,\n"
        b"    )\n",
    ),
    (
        b"    return DiagnosticSession(refreshing(lambda: export()[0], initial)),"
        b" config, identity\n",
        SESSION_BLOCK,
    ),
    (
        b"def operator_session(profile):\n    result, config, identity = session(profile)\n",
        b"def operator_session(profile, base=None):\n"
        b"    # Reuse the stage's checked base session instead of a second export mid-stage.\n"
        b"    result, config, identity = base or session(profile)\n",
    ),
]
CONTRACT_PAIRS = [
    (
        b"def operator_session(profile):\n"
        b"    from phase4_credentials import operator_session as create\n\n"
        b"    return create(profile)\n",
        b"def operator_session(profile, base=None):\n"
        b"    from phase4_credentials import operator_session as create\n\n"
        b"    return create(profile, base)\n",
    ),
]
DEPLOY_PAIRS = [
    (
        b"    read, config, _ = session(args.profile)\n",
        b"    base = session(args.profile)\n    read, config, _ = base\n",
    ),
    (
        b"        deploy, config = operator_session(args.profile)\n",
        b"        deploy, config = operator_session(args.profile, base)\n",
    ),
]


def credentials_patch():
    """R11's credentials module plus only the refresh floor and base-session reuse."""
    return replace_exact(blob(PREFIX + "phase4_credentials.py"), CREDENTIAL_PAIRS)


def contract_patch():
    """R11's contract module plus only the base session passed through to the operator."""
    return replace_exact(blob(PREFIX + "phase4_contract.py"), CONTRACT_PAIRS)


def deploy_patch():
    """R11's deploy launcher plus only one base session per stage, reused for the operator."""
    return replace_exact(blob(PREFIX + "phase4_deploy.py"), DEPLOY_PAIRS)


def r7_dispatch():
    """R11's R7 module plus exactly two R12 dispatch insertions, ahead of R11's."""
    source = blob(PREFIX + "phase4_reconcile_r7.py")
    source = r11.r10.insert_after(
        source,
        b"def verify_revision(manifest):\n",
        b'    if "amendmentR12" in manifest:\n'
        b"        from phase4_reconcile_r12 import verify_revision as verify_r12\n\n"
        b"        return verify_r12(manifest)\n",
    )
    return r11.r10.insert_after(
        source,
        b"def require_reconciled(manifest, path, state, record):\n",
        b'    if "amendmentR12" in manifest:\n'
        b"        from phase4_reconcile_r12 import require_reconciled as require_r12\n\n"
        b"        return require_r12(manifest, path, state, record)\n",
    )


def verify_revision(manifest):
    old = previous_manifest()
    require(manifest.get("amendmentR12") == AMENDMENT, "r12_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR12"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {PREFIX + n for n in ADDED},
        "r12_file_scope",
    )
    for name, digest in old["filesSha256"].items():
        if name not in {PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][name] == digest, "unaffected_package_changed")
    require(
        (DIRECTORY / "phase4_reconcile_r7.py").read_bytes() == r7_dispatch()
        and (DIRECTORY / "phase4_credentials.py").read_bytes() == credentials_patch()
        and (DIRECTORY / "phase4_deploy.py").read_bytes() == deploy_patch()
        and (DIRECTORY / "phase4_contract.py").read_bytes() == contract_patch(),
        "only_exact_r12_patches",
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
        "r12_file_scope",
    )
    manifest["filesSha256"] = {n: sha((ROOT / n).read_bytes()) for n in names}
    manifest["amendmentR12"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def require_history(manifest, path, state, record):
    require(manifest.get("amendmentR12") == AMENDMENT, "r12_amendment_binding")
    h = state.get("reconciliationR12", {})
    previous = h.get("previousJournal", {})
    require(
        h.get("previousJournalSha256") == OLD_JOURNAL
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL
        and h.get("previousApproval") == OLD_APPROVAL
        and h.get("previousApprovalSha256") == OLD_APPROVAL_HASH
        and h.get("approvedHead") == record["approvedHead"]
        and h.get("approvalReference") == record["reference"] == REFERENCE
        and h.get("recordedStage") == "migrate"
        and h.get("privateTaskArn") == TASK
        and h.get("completionRecord") == COMPLETION,
        "approved_r12_reconciliation_required",
    )
    old = previous["state"]
    for name in [
        *(k for k in old if k.startswith("reconciliation")),
        "r10TrustAttempted",
        "r10Failure",
        "r11TrustVerified",
    ]:
        require(state.get(name) == old.get(name), "prior_history_changed")
    require(
        old.get("completed") == ["prerequisites", "publish-api", "dormant"]
        and state["completed"][:4] == [*old["completed"], "migrate"]
        and state.get("r11TrustVerified") is True
        and state.get("publicationAttempts") == old["publicationAttempts"] == 2
        and state.get("apiTaskArn") == old["apiTaskArn"] == TASK_DEFINITION
        and state.get("dormantApplied") == old["dormantApplied"]
        and state.get("privateRuns", 0) >= old["privateRuns"] == 1,
        "r12_checkpoint_changed",
    )
    # The embedded R11 journal still satisfies every R11/R10/R9 binding under R11's approval.
    r11.require_reconciled(r11_manifest(), ROOT / "infra/.tools" / OLD_STATE, old, OLD_APPROVAL)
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
    require(path.resolve() == expected.resolve(), "r12_state_path")


def r11_manifest():
    return previous_manifest()


def require_reconciled(manifest, path, state, record):
    """Every later stage requires the recorded migration and the embedded R11 checks."""
    require_history(manifest, path, state, record)


def authenticate(raw, password):
    wrapper = json.loads(raw)
    key = r11.r10.r9.r7.r6.r4.r1.journal_key(password, OLD_HASH)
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
    """Read-only: the one migration task, its completion record, and an unchanged stack."""
    from phase4_deploy import pipeline

    events = []
    for page in (
        read.client("cloudtrail", config=config)
        .get_paginator("lookup_events")
        .paginate(
            LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": "RunTask"}],
            StartTime=datetime.fromisoformat(CHECKPOINT.replace("Z", "+00:00")),
        )
    ):
        events.extend(page["Events"])
    require(len(events) == 1, "exactly_one_private_task_since_checkpoint")
    event = json.loads(events[0]["CloudTrailEvent"])
    tasks = (event.get("responseElements") or {}).get("tasks") or [{}]
    require(
        event.get("eventID") == RUN_EVENT["eventId"]
        and event.get("requestID") == RUN_EVENT["requestID"]
        and event.get("eventTime") == RUN_EVENT["eventTime"]
        and event.get("eventSource") == "ecs.amazonaws.com"
        and not event.get("errorCode")
        and event.get("userIdentity", {}).get("arn") == OPERATOR_SESSION
        and len(tasks) == 1
        and tasks[0].get("taskArn") == TASK
        and tasks[0].get("taskDefinitionArn") == TASK_DEFINITION
        and tasks[0].get("startedBy") == RUN_EVENT["startedBy"],
        "private_task_event_changed",
    )
    # ECS keeps stopped tasks visible for about an hour; if still visible it must agree.
    described = read.client("ecs", config=config).describe_tasks(
        cluster=r11.r10.r9.CLUSTER, tasks=[TASK]
    )
    if described.get("tasks"):
        task = described["tasks"][0]
        require(
            task.get("lastStatus") == "STOPPED"
            and len(task.get("containers", [])) == 1
            and task["containers"][0].get("exitCode") == 0
            and task.get("taskDefinitionArn") == TASK_DEFINITION,
            "private_task_outcome_changed",
        )
    else:
        require(
            [f.get("reason") for f in described.get("failures", [])] == ["MISSING"],
            "private_task_outcome_changed",
        )
    logs, log, token = read.client("logs", config=config), [], None
    while True:
        page = logs.get_log_events(
            logGroupName=LOG_GROUP,
            logStreamName=STREAM,
            startFromHead=True,
            **({"nextToken": token} if token else {}),
        )
        log.extend(page["events"])
        if not page.get("nextForwardToken") or page["nextForwardToken"] == token:
            break
        token = page["nextForwardToken"]
    records = []
    for item in log:
        try:
            value = json.loads(item["message"])
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict) and "phase4PrivateCompleted" in value:
            records.append(value)
    require(records == [COMPLETION], "private_task_completion_changed")
    services = read.client("ecs", config=config).describe_services(
        cluster=r11.r10.r9.CLUSTER, services=["marathon-photo-dev-api"]
    )
    require(
        not services.get("failures")
        and len(services["services"]) == 1
        and services["services"][0]["taskDefinition"] == manifest["rollback"]["apiTaskArn"],
        "api_service_moved",
    )
    present = read.client("iam", config=config).get_role_policy(
        RoleName=r11.ROLE, PolicyName="P6Phase4Release"
    )["PolicyDocument"]
    require(
        canonical(present) == canonical(r11.r10.r9.grant(manifest, sender)),
        "r9_final_grant_changed",
    )
    require(r11.same_meaning(r11.r10.trust(read, config)), "operator_trust_meaning")
    # The launcher's own post-stage check, which the aborted run never reached.
    pipeline(read, config, manifest)


def reconcile(tools, password, digest, record, check):
    require(tools.resolve() == (ROOT / "infra/.tools").resolve(), "r12_journal_directory")
    target = tools / NEW_STATE
    require(not target.exists(), "r12_reconciliation_already_exists")
    require(record["reference"] == REFERENCE, "r12_approval_required")
    paths = sorted(tools.glob("phase4-execution-state*.json")) + sorted(
        tools.glob("phase4-approval*.json")
    )
    raws = {p: p.read_bytes() for p in paths}
    source = tools / OLD_STATE
    approval_raw = raws.get(tools / "phase4-approval-r11.json", b"")
    require(
        sha(raws.get(source, b"")) == OLD_JOURNAL
        and sha(approval_raw) == OLD_APPROVAL_HASH
        and json.loads(approval_raw) == OLD_APPROVAL,
        "r11_failure_binding",
    )
    state = authenticate(raws[source], password)
    r11.require_reconciled(r11_manifest(), source, state, OLD_APPROVAL)
    require(
        state.get("completed") == ["prerequisites", "publish-api", "dormant"]
        and state.get("attempting") == "migrate"
        and state.get("failure") == FAILURE
        and state.get("privateRuns") == 1
        and state.get("privateTaskArn") == TASK
        and state.get("privateTaskMode") == "migrate"
        and state.get("r11TrustVerified") is True
        and not state.get("otpChallengeRequested")
        and not state.get("authorizedRecoveries")
        and not state.get("recoveryRestriction")
        and "reconciliationR12" not in state,
        "only_reviewed_r11_migrate_abort_recoverable",
    )
    check(state)
    require(
        all(p.read_bytes() == raw for p, raw in raws.items()), "journals_changed_during_preflight"
    )
    state = copy.deepcopy(state)
    state["manifest"] = digest
    state["reconciliationR12"] = {
        "previousJournal": json.loads(raws[source]),
        "previousJournalSha256": OLD_JOURNAL,
        "previousApproval": OLD_APPROVAL,
        "previousApprovalSha256": OLD_APPROVAL_HASH,
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "recordedStage": "migrate",
        "privateTaskArn": TASK,
        "completionRecord": COMPLETION,
        "preservedFilesSha256": {p.name: sha(raw) for p, raw in raws.items()},
    }
    # Exactly what the launcher records after a successful stage; no task is rerun.
    state["completed"].append("migrate")
    state.pop("attempting")
    state.pop("failure")
    r11.r10.r9.r7.r6.r4.r3.write_exclusive(target, state, password, digest)
    return state


def main():
    from phase4_contract import verify_package
    from phase4_deploy import sender_settings
    from phase4_diagnostics import set_stage

    set_stage("recovery")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--profile", default="marathon-dev")
    parser.add_argument("--prepare-journal", action="store_true")
    args = parser.parse_args()
    file = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(file)
    verify_revision(manifest)
    if not args.prepare_journal:
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(args.approval is not None, "r12_approval_required")
    manifest, digest, record = approval(file, args.approval)
    require(record["reference"] == REFERENCE, "r12_approval_required")
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
    reconcile(
        ROOT / "infra/.tools",
        password,
        digest,
        record,
        lambda state: live_preflight(read, config, manifest, sender),
    )
    print(json.dumps({"reconciled": True, "awsMutations": 0, "existingJournalsPreserved": True}))


if __name__ == "__main__":
    safe_main(main)
