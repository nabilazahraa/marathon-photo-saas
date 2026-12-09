"""Pinned R3 recovery plus separately approved same-package publication/rollback recovery."""

import argparse
import copy
import hmac
import json
import re
import subprocess
from pathlib import Path

import phase4_reconcile as r1
import phase4_reconcile_r2 as r2
from phase4_contract import (
    ACCOUNT,
    DIRECTORY,
    IMAGE,
    ROOT,
    approval,
    canonical,
    require,
    safe_main,
    session,
    sha,
    verify_package,
)
from phase4_diagnostics import set_stage

OLD_HEAD = "5ea8b89b79b2c3d215d6fcc58cf3b508257814ba"
OLD_HASH = "b732a868031b745b6c74ea88e423962378f6608e3f2df920cc943ace8e77bd36"
OLD_JOURNAL = "a936a994b1c6f3d35be4061a64bc102cba1c78f718360f085102f8a675543b96"
OLD_APPROVAL = {
    "reference": "P6-001-PHASE4-20261208-R2",
    "approvedBy": "Shaheer Tariq",
    "approvedHead": OLD_HEAD,
    "manifestSha256": OLD_HASH,
    "gate": "production_aws",
}
NEW_STATE = "phase4-execution-state-r3.json"
AMENDMENT = {
    "revision": 3,
    "previousHead": OLD_HEAD,
    "previousManifestSha256": OLD_HASH,
    "previousJournalSha256": OLD_JOURNAL,
    "previousApprovalReference": OLD_APPROVAL["reference"],
    "stateFilename": NEW_STATE,
    "publicationAttemptLimit": 3,
    "futureRecovery": ["retry-publish", "rollback-only"],
}
PREFIX = "infra/operations/p6-001/"
CHANGED = {
    "amend_phase4.py",
    "phase4_contract.py",
    "phase4_deploy.py",
    "phase4_diagnostics.py",
    "phase4_launch.py",
    "phase4_migration.py",
    "phase4_otp.py",
    "phase4_private_task.py",
    "phase4_publish.py",
    "phase4_reconcile.py",
    "phase4_reconcile_r2.py",
    "test_phase4_amendment.py",
    "test_phase4_launchers.py",
    "test_phase4_prerequisites_r2.py",
}
ADDED = {"phase4_credentials.py", "phase4_reconcile_r3.py", "test_phase4_release_r3.py"}


def previous_manifest():
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", OLD_HEAD, "origin/main"],
        cwd=ROOT,
        capture_output=True,
    )
    require(result.returncode == 0, "previous_human_merge_required")

    def blob(relative):
        p = subprocess.run(
            ["git", "show", OLD_HEAD + ":" + relative], cwd=ROOT, capture_output=True
        )
        require(p.returncode == 0, "previous_history_required")
        return p.stdout

    raw = blob(r1.MANIFEST_PATH)
    require(sha(raw) == OLD_HASH, "previous_manifest_binding")
    manifest = json.loads(raw)
    for relative, digest in manifest["filesSha256"].items():
        require(sha(blob(relative)) == digest, "previous_package_binding")
    return manifest


def verify_revision(manifest):
    if "amendmentR4" in manifest:
        from phase4_reconcile_r4 import verify_revision as verify_r4

        return verify_r4(manifest)
    old = previous_manifest()
    require(manifest.get("amendmentR3") == AMENDMENT, "r3_amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendmentR3"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | {PREFIX + n for n in ADDED},
        "r3_file_scope",
    )
    for relative, digest in old["filesSha256"].items():
        if relative not in {PREFIX + n for n in CHANGED}:
            require(manifest["filesSha256"][relative] == digest, "unaffected_package_changed")
    return old


def freeze():
    manifest = previous_manifest()
    names = set(manifest["filesSha256"]) | {PREFIX + n for n in ADDED}
    actual = {
        p.relative_to(ROOT).as_posix()
        for p in [*DIRECTORY.glob("*.py"), *(DIRECTORY / "phase4").glob("*.json")]
        if p.name != "operation.json"
    }
    require(names == actual, "r3_file_scope")
    for name in names:
        digest = sha((ROOT / name).read_bytes())
        if name not in {PREFIX + n for n in CHANGED | ADDED}:
            require(digest == manifest["filesSha256"][name], "unaffected_package_changed")
        manifest["filesSha256"][name] = digest
    manifest["amendmentR3"] = AMENDMENT
    verify_revision(manifest)
    raw = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    (DIRECTORY / "phase4/operation.json").write_bytes(raw)
    print(json.dumps({"manifestSha256": sha(raw), "awsCalls": 0}))


def installed_prerequisites(read, config, manifest, baseline=None, operator_policy=None):
    from phase4_deploy import PHASE4, policy, sender_settings

    if baseline is None:
        baseline = json.loads((PHASE4 / "reconciliation-baseline.json").read_bytes())
    sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
    baseline["roles"]["MarathonPhotoDevDeploymentOperator"]["inline"]["P6Phase4Release"] = sha(
        canonical(policy(manifest, sender) if operator_policy is None else operator_policy)
    )
    baseline["roles"]["MarathonPhotoDev-HostedExecution"]["inline"][
        "P6Phase4TaskDefinitionRead"
    ] = sha(canonical(json.loads((PHASE4 / "hosted-execution-read.policy.json").read_bytes())))
    arn = manifest["prerequisites"]["hostedBoundaryArn"]
    iam = read.client("iam", config=config)
    meta = iam.get_policy(PolicyArn=arn)["Policy"]
    versions = r1.no_truncation(iam.list_policy_versions(PolicyArn=arn), "Versions")
    old = baseline["managed"][arn]
    ids = sorted(v["VersionId"] for v in versions)
    require(
        set(ids) > set(old["versions"])
        and len(ids) == len(old["versions"]) + 1
        and meta["DefaultVersionId"] not in old["versions"],
        "installed_boundary_versions_changed",
    )
    baseline["managed"][arn] = {
        "sha256": sha(
            canonical(json.loads((PHASE4 / "hosted-execution-boundary.policy.json").read_bytes()))
        ),
        "defaultVersion": meta["DefaultVersionId"],
        "versions": ids,
    }
    r1.verify_iam_baseline(read, config, baseline)
    return baseline


def publication_preflight(read, config, manifest, artifacts):
    import tarfile

    from phase4_contract import REPOSITORY
    from phase4_publish import verified_available
    from seal_phase4_artifacts import seal_api

    require(
        seal_api(artifacts / "api.oci.tar", artifacts / "application-source.tar")
        == manifest["artifacts"]["api"],
        "api_artifact_binding",
    )
    with tarfile.open(artifacts / "api.oci.tar") as handle:
        index = json.load(handle.extractfile("index.json"))
        raw = handle.extractfile("blobs/sha256/" + index["manifests"][0]["digest"][7:]).read()
        image = json.loads(raw)
    ecr = read.client("ecr", config=config)
    repository = ecr.describe_repositories(registryId=ACCOUNT, repositoryNames=[REPOSITORY])[
        "repositories"
    ]
    require(
        len(repository) == 1
        and repository[0]["repositoryArn"]
        == f"arn:aws:ecr:us-east-1:{ACCOUNT}:repository/{REPOSITORY}"
        and repository[0]["imageTagMutability"] == "IMMUTABLE",
        "repository_binding",
    )
    found = ecr.batch_get_image(
        registryId=ACCOUNT,
        repositoryName=REPOSITORY,
        imageIds=[{"imageTag": "p6-phase4-ba196f6"}],
        acceptedMediaTypes=[image["mediaType"]],
    )
    require(
        set(found) >= {"images", "failures"}
        and not any(f["failureCode"] != "ImageNotFound" for f in found["failures"]),
        "registry_read_failed",
    )
    if found["images"]:
        require(
            len(found["images"]) == 1
            and not found["failures"]
            and found["images"][0]["imageId"]["imageDigest"] == IMAGE
            and found["images"][0]["imageManifest"].encode() == raw,
            "existing_tag_conflict",
        )
    descriptors = [image["config"], *image["layers"]]
    result = ecr.batch_check_layer_availability(
        registryId=ACCOUNT,
        repositoryName=REPOSITORY,
        layerDigests=[d["digest"] for d in descriptors],
    )
    present = verified_available(result, descriptors)
    return {
        "verifiedAvailableBlobs": len(present),
        "totalBlobs": len(descriptors),
        "identicalTagPresent": bool(found["images"]),
    }


def initial_preflight(read, config, manifest, artifacts):
    baseline = installed_prerequisites(read, config, manifest)
    r1.live_preflights(read, config, manifest, baseline=baseline)
    return publication_preflight(read, config, manifest, artifacts)


def authenticate_previous(raw, first, second, password):
    require(sha(raw) == OLD_JOURNAL, "r2_journal_changed")
    wrapper = json.loads(raw)
    state = wrapper["state"]
    require(
        set(wrapper) == {"state", "mac"}
        and set(state)
        == {"manifest", "completed", "attempting", "reconciliation", "reconciliationR2"}
        and state["manifest"] == OLD_HASH
        and state["completed"] == ["prerequisites"]
        and state["attempting"] == "publish-api",
        "only_observed_publication_recoverable",
    )
    require(
        hmac.compare_digest(
            hmac.digest(r1.journal_key(password, OLD_HASH), canonical(state), "sha256").hex(),
            wrapper["mac"],
        ),
        "r2_journal_authentication",
    )
    previous = r2.authenticate_previous(second, first, password)
    require(state["reconciliationR2"]["previousJournal"] == previous, "r2_history_changed")
    r2.require_reconciled(
        {"amendmentR2": r2.AMENDMENT}, ROOT / "infra/.tools" / r2.NEW_STATE, state, OLD_APPROVAL
    )
    return wrapper


def require_reconciled(manifest, path, state, record):
    if "amendmentR4" in manifest:
        from phase4_reconcile_r4 import require_reconciled as require_r4

        return require_r4(manifest, path, state, record)
    if "amendmentR3" not in manifest:
        return r2.require_reconciled(manifest, path, state, record)
    history = state.get("reconciliationR3", {})
    previous = history.get("previousJournal")
    require(
        history.get("previousManifestSha256") == OLD_HASH
        and history.get("previousJournalSha256") == OLD_JOURNAL
        and history.get("approvedHead") == record["approvedHead"]
        and history.get("approvalReference") == record["reference"]
        and record["reference"]
        not in {r1.OLD_REFERENCE, r2.OLD_APPROVAL["reference"], OLD_APPROVAL["reference"]}
        and history.get("readOnlyPreflightsPassed") is True
        and isinstance(previous, dict)
        and sha(canonical(previous) + b"\n") == OLD_JOURNAL,
        "approved_r3_reconciliation_required",
    )
    require(
        state.get("reconciliation") == previous["state"]["reconciliation"]
        and state.get("reconciliationR2") == previous["state"]["reconciliationR2"],
        "prior_history_changed",
    )
    expected = ROOT / "infra/.tools" / NEW_STATE
    recoveries = state.get("authorizedRecoveries", [])
    if recoveries:
        plan = recoveries[-1]["plan"]
        expected = (
            ROOT / "infra/.tools" / ("phase4-execution-recovery-" + sha(canonical(plan)) + ".json")
        )
    require(path.resolve() == expected.resolve(), "r3_state_path")


def write_exclusive(target, state, password, digest):
    wrapper = {
        "state": state,
        "mac": hmac.digest(r1.journal_key(password, digest), canonical(state), "sha256").hex(),
    }
    with target.open("xb") as stream:
        stream.write(canonical(wrapper) + b"\n")


def reconcile(source, original, second, target, password, digest, record, check):
    tools = ROOT / "infra/.tools"
    require(
        source.resolve() == (tools / r2.NEW_STATE).resolve()
        and original.resolve() == (tools / "phase4-execution-state.json").resolve()
        and second.resolve() == (tools / r1.NEW_STATE).resolve()
        and target.resolve() == (tools / NEW_STATE).resolve(),
        "r3_journal_paths",
    )
    require(not target.exists(), "r3_reconciliation_already_exists")
    raws = [p.read_bytes() for p in [source, original, second]]
    wrapper = authenticate_previous(*raws, password)
    require(
        record["reference"]
        not in {r1.OLD_REFERENCE, r2.OLD_APPROVAL["reference"], OLD_APPROVAL["reference"]},
        "r3_approval_required",
    )
    check()
    require(
        [p.read_bytes() for p in [source, original, second]] == raws,
        "journals_changed_during_preflight",
    )
    state = copy.deepcopy(wrapper["state"])
    state["manifest"] = digest
    state.pop("attempting")
    state["publicationAttempts"] = 1
    state["reconciliationR3"] = {
        "previousJournal": wrapper,
        "previousManifestSha256": OLD_HASH,
        "previousJournalSha256": OLD_JOURNAL,
        "approvedHead": record["approvedHead"],
        "approvalReference": record["reference"],
        "readOnlyPreflightsPassed": True,
    }
    write_exclusive(target, state, password, digest)
    return state


def recover_same_package(source, plan, grant, password, digest, record, manifest, check):
    from phase4_deploy import journal

    require(
        source.resolve().is_relative_to((ROOT / "infra/.tools").resolve()), "private_state_path"
    )
    raw = source.read_bytes()
    state = journal(source, digest, r1.journal_key(password, digest))
    require_reconciled(manifest, source, state, record)
    require(
        set(plan) == {"manifestSha256", "sourceJournalSha256", "stage", "action"}
        and plan["manifestSha256"] == digest
        and plan["sourceJournalSha256"] == sha(raw)
        and plan["stage"]
        == (
            state.get("attempting")
            or ("otp" if state.get("otpChallengeRequested") and state.get("failure") else None)
        )
        and plan["action"]
        in (AMENDMENT["futureRecovery"] + (["retry-dormant"] if "amendmentR6" in manifest else [])),
        "recovery_plan_binding",
    )
    plan_hash = sha(canonical(plan))
    require(
        set(grant)
        == {
            "manifestSha256",
            "approvedHead",
            "approvedBy",
            "gate",
            "reference",
            "recoveryPlanSha256",
        }
        and grant["manifestSha256"] == digest
        and grant["approvedHead"] == record["approvedHead"]
        and grant["approvedBy"] in {"Shaheer Tariq", "nabilazahraa"}
        and grant["gate"] == "production_aws"
        and grant["recoveryPlanSha256"] == plan_hash
        and re.fullmatch(r"P6-001-[A-Z0-9-]{8,100}", grant["reference"] or "")
        and grant["reference"]
        not in {
            record["reference"],
            r1.OLD_REFERENCE,
            r2.OLD_APPROVAL["reference"],
            OLD_APPROVAL["reference"],
        },
        "specific_recovery_approval_required",
    )
    require(
        not any(
            x["grant"]["reference"] == grant["reference"]
            for x in state.get("authorizedRecoveries", [])
        ),
        "recovery_approval_reused",
    )
    if plan["action"] == "retry-publish":
        require(
            state.get("recoveryRestriction") is None
            and state["completed"] == ["prerequisites"]
            and plan["stage"] == "publish-api"
            and 0 < state.get("publicationAttempts", 0) < 3,
            "publication_recovery_scope",
        )
    elif plan["action"] == "retry-dormant":
        from phase4_reconcile_r6 import APPLIED

        require(
            state.get("recoveryRestriction") is None
            and state["completed"] == ["prerequisites", "publish-api"]
            and plan["stage"] == "dormant"
            and state.get("dormantApplied") == APPLIED
            and state.get("logsPermissionApplied") is True,
            "dormant_recovery_scope",
        )
    else:
        require(
            plan["stage"]
            in {
                "prerequisites",
                "publish-api",
                "dormant",
                "migrate",
                "api",
                "frontend",
                "forwarding",
                "activate",
                "acceptance",
                "rollback",
                "cleanup-permissions",
                "otp",
            },
            "rollback_recovery_scope",
        )
    target = ROOT / "infra/.tools" / ("phase4-execution-recovery-" + plan_hash + ".json")
    require(not target.exists(), "recovery_already_exists")
    check(plan["action"])
    require(source.read_bytes() == raw, "journal_changed_during_preflight")
    state.setdefault("authorizedRecoveries", []).append(
        {"plan": plan, "grant": grant, "sourceJournal": json.loads(raw)}
    )
    if plan["action"] in {"retry-publish", "retry-dormant"}:
        state.pop("attempting")
    else:
        state["recoveryRestriction"] = "rollback-only"
    write_exclusive(target, state, password, digest)
    return target


def main():
    set_stage("recovery")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--old-approval", type=Path)
    parser.add_argument("--profile", default="marathon-dev")
    parser.add_argument("--prepare-journal", action="store_true")
    parser.add_argument("--state", type=Path)
    parser.add_argument("--recovery-plan", type=Path)
    parser.add_argument("--recovery-approval", type=Path)
    parser.add_argument(
        "--artifacts", type=Path, default=ROOT / "infra/.tools/phase4-artifacts-47919628465/api"
    )
    args = parser.parse_args()
    path = DIRECTORY / "phase4/operation.json"
    manifest, digest = verify_package(path)
    verify_revision(manifest)
    if not args.prepare_journal:
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(args.approval is not None, "grouped_approval_required")
    manifest, digest, record = approval(path, args.approval)
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    if args.recovery_plan:
        require(
            args.state is not None and args.recovery_approval is not None,
            "specific_recovery_approval_required",
        )

        def check(action):
            from phase4_deploy import health, pipeline

            if action == "retry-dormant":
                from phase4_deploy import journal
                from phase4_reconcile_r6 import live_preflight

                current = journal(args.state, digest, r1.journal_key(password, digest))
                live_preflight(read, config, manifest, current, permission_applied=True)
            elif action == "retry-publish":
                initial_preflight(read, config, manifest, args.artifacts)
            else:
                pipeline(read, config, manifest)
                health()

        target = recover_same_package(
            args.state,
            json.loads(args.recovery_plan.read_bytes()),
            json.loads(args.recovery_approval.read_bytes()),
            password,
            digest,
            record,
            manifest,
            check,
        )
    else:
        require(
            args.old_approval is not None
            and json.loads(args.old_approval.read_bytes()) == OLD_APPROVAL,
            "r2_approval_binding",
        )
        tools = ROOT / "infra/.tools"
        target = tools / NEW_STATE
        reconcile(
            tools / r2.NEW_STATE,
            tools / "phase4-execution-state.json",
            tools / r1.NEW_STATE,
            target,
            password,
            digest,
            record,
            lambda: initial_preflight(read, config, manifest, args.artifacts),
        )
    print(
        json.dumps(
            {
                "reconciled": True,
                "existingJournalsPreserved": True,
                "awsMutations": 0,
                "stateFilename": target.name,
                "manifestSha256": digest,
            }
        )
    )


if __name__ == "__main__":
    safe_main(main)
