"""Review-bound recovery of this one pre-write failure; never edits the old journal."""

from __future__ import annotations

import argparse
import hmac
import json
import subprocess
from pathlib import Path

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

OLD_HEAD = "e8c1a2792cf2d1d212ec220fc57a6b9525b8382f"
OLD_MANIFEST = "4f34b0ca60445dcfa8cc819fb7fe789f56adfe86741a3c92e3fc2ccd6a0684c1"
OLD_JOURNAL = "a697d121bf134421008114e8f24b10b3269501ba940bab8c4c2e65bc505e4240"
OLD_REFERENCE = "P6-001-PHASE4-20261208"
MANIFEST_PATH = "infra/operations/p6-001/phase4/operation.json"
NEW_STATE = "phase4-execution-state-r1.json"
AMENDMENT = {
    "revision": 1,
    "originalHead": OLD_HEAD,
    "originalManifestSha256": OLD_MANIFEST,
    "originalJournalSha256": OLD_JOURNAL,
    "originalApprovalReference": OLD_REFERENCE,
    "stateFilename": NEW_STATE,
    "purpose": "Exact RuntimeBoundary literal-asterisk warning; authenticated pre-write recovery",
}
CHANGED_FILES = {
    "infra/operations/p6-001/phase4_deploy.py",
    "infra/operations/p6-001/phase4_otp.py",
}
ADDED_FILES = {
    "infra/operations/p6-001/amend_phase4.py",
    "infra/operations/p6-001/phase4_policy_validation.py",
    "infra/operations/p6-001/phase4_reconcile.py",
    "infra/operations/p6-001/test_phase4_amendment.py",
    "infra/operations/p6-001/phase4/reconciliation-baseline.json",
}


def original_blob(relative):
    result = subprocess.run(
        ["git", "show", OLD_HEAD + ":" + relative], cwd=ROOT, capture_output=True
    )
    require(result.returncode == 0, "original_package_history_required")
    return result.stdout


def original_manifest():
    merged = subprocess.run(
        ["git", "merge-base", "--is-ancestor", OLD_HEAD, "origin/main"],
        cwd=ROOT,
        capture_output=True,
    )
    require(merged.returncode == 0, "original_human_merge_required")
    raw = original_blob(MANIFEST_PATH)
    require(sha(raw) == OLD_MANIFEST, "original_manifest_binding")
    value = json.loads(raw)
    for relative, expected in value["filesSha256"].items():
        require(sha(original_blob(relative)) == expected, "original_package_binding")
    return value


def verify_amendment(manifest):
    if "amendmentR2" in manifest:
        from phase4_reconcile_r2 import verify_revision

        return verify_revision(manifest)
    old = original_manifest()
    require(manifest.get("amendment") == AMENDMENT, "amendment_binding")
    require(
        {k: v for k, v in manifest.items() if k not in {"filesSha256", "amendment"}}
        == {k: v for k, v in old.items() if k != "filesSha256"},
        "release_scope_changed",
    )
    require(
        set(manifest["filesSha256"]) == set(old["filesSha256"]) | ADDED_FILES,
        "amendment_file_scope",
    )
    for relative, expected in old["filesSha256"].items():
        if relative not in CHANGED_FILES:
            require(manifest["filesSha256"][relative] == expected, "unaffected_package_changed")
    return old


def journal_key(password, digest):
    return hmac.digest(password.encode(), b"P6_PHASE4_JOURNAL|" + digest.encode(), "sha256")


def authenticate_failure(raw, password):
    require(sha(raw) == OLD_JOURNAL, "original_journal_changed")
    wrapper = json.loads(raw)
    require(set(wrapper) == {"state", "mac"}, "original_journal_fields")
    require(
        wrapper["state"]
        == {"manifest": OLD_MANIFEST, "completed": [], "attempting": "prerequisites"},
        "only_reviewed_prewrite_failure_recoverable",
    )
    require(
        hmac.compare_digest(
            hmac.digest(
                journal_key(password, OLD_MANIFEST), canonical(wrapper["state"]), "sha256"
            ).hex(),
            wrapper["mac"],
        ),
        "original_journal_authentication",
    )
    return wrapper


def require_reconciled(manifest, path, state, record):
    if "amendment" not in manifest:
        return
    require(
        path.resolve() == (ROOT / "infra/.tools" / NEW_STATE).resolve(), "reconciled_state_path"
    )
    recovery = state.get("reconciliation", {})
    require(
        recovery.get("originalJournalSha256") == OLD_JOURNAL
        and recovery.get("originalManifestSha256") == OLD_MANIFEST
        and recovery.get("approvedHead") == record["approvedHead"]
        and recovery.get("approvalReference") == record["reference"]
        and record["reference"] != OLD_REFERENCE
        and recovery.get("readOnlyPreflightsPassed") is True,
        "approved_reconciliation_required",
    )
    # The prior failed attempt remains embedded in the new authenticated history.
    original = recovery.get("originalJournal")
    require(
        isinstance(original, dict) and sha(canonical(original) + b"\n") == OLD_JOURNAL,
        "original_attempt_history_required",
    )


def no_truncation(result, field):
    require(
        isinstance(result.get(field), list)
        and result.get("IsTruncated") is False
        and not result.get("Marker"),
        "incomplete_iam_baseline_read",
    )
    return result[field]


def verify_iam_baseline(read, config, baseline):
    iam = read.client("iam", config=config)
    for name, expected in baseline["roles"].items():
        role = iam.get_role(RoleName=name)["Role"]
        names = no_truncation(iam.list_role_policies(RoleName=name), "PolicyNames")
        attached = no_truncation(iam.list_attached_role_policies(RoleName=name), "AttachedPolicies")
        actual = {
            "trustSha256": sha(canonical(role["AssumeRolePolicyDocument"])),
            "boundaryArn": role.get("PermissionsBoundary", {}).get("PermissionsBoundaryArn"),
            "inline": {
                n: sha(
                    canonical(iam.get_role_policy(RoleName=name, PolicyName=n)["PolicyDocument"])
                )
                for n in names
            },
            "attached": sorted(a["PolicyArn"] for a in attached),
        }
        require(actual == expected, "prerequisites_role_baseline_changed")
    for arn, expected in baseline["managed"].items():
        meta = iam.get_policy(PolicyArn=arn)["Policy"]
        doc = iam.get_policy_version(PolicyArn=arn, VersionId=meta["DefaultVersionId"])[
            "PolicyVersion"
        ]["Document"]
        versions = no_truncation(iam.list_policy_versions(PolicyArn=arn), "Versions")
        require(
            {
                "sha256": sha(canonical(doc)),
                "defaultVersion": meta["DefaultVersionId"],
                "versions": sorted(v["VersionId"] for v in versions),
            }
            == expected,
            "prerequisites_managed_baseline_changed",
        )


def live_preflights(read, config, manifest, baseline=None, applied=(), rolled_back=()):
    from phase4_deploy import (
        health,
        pipeline,
        sender_settings,
        ses_preflight,
        validate_policies,
    )
    from phase4_publish import gen3

    if baseline is None:
        baseline = json.loads((DIRECTORY / "phase4/reconciliation-baseline.json").read_bytes())
    verify_iam_baseline(read, config, baseline)
    cf = read.client("cloudformation", config=config)
    for name, binding in manifest["stacks"].items():
        stack = cf.describe_stacks(StackName=binding["id"])["Stacks"][0]
        require(
            stack["StackStatus"]
            in (
                {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}
                if name in rolled_back
                else {"CREATE_COMPLETE", "UPDATE_COMPLETE"}
            ),
            "stack_not_stable",
        )
        body = cf.get_template(StackName=binding["id"], TemplateStage="Original")["TemplateBody"]
        if isinstance(body, str):
            body = json.loads(body)
        expected = (
            sha((DIRECTORY / "phase4" / (name + ".candidate.template.json")).read_bytes())
            if name in applied
            else binding["baselineSha256"]
        )
        require(sha(canonical(body) + b"\n") == expected, "stack_baseline_changed")
    services = read.client("ecs", config=config).describe_services(
        cluster="marathon-photo-dev", services=["marathon-photo-dev-api"]
    )
    require(
        services.get("failures") == []
        and len(services["services"]) == 1
        and services["services"][0]["taskDefinition"] == manifest["rollback"]["apiTaskArn"],
        "api_baseline_changed",
    )
    aliases = gen3(
        read, "list-aliases", {"AppName": "marathon-photo-dev-web", "EnvironmentName": "production"}
    )
    require(not aliases.get("NextToken"), "incomplete_frontend_baseline")
    require(
        sum(
            a.get("Type") == "ENVIRONMENT"
            and a.get("RoutingConfig")
            == [{"DeploymentId": manifest["rollback"]["frontendDeploymentId"], "Weight": 100}]
            for a in aliases["Aliases"]
        )
        == 1,
        "frontend_baseline_changed",
    )
    pipeline(read, config, manifest)
    ses_preflight(read, config, manifest)
    health()
    sender = sender_settings(read, config)["MARATHON_EMAIL_SENDER_ADDRESS"]
    validate_policies(read, config, manifest, sender)


def reconcile(source, target, password, digest, record, check):
    require(
        source.resolve() == (ROOT / "infra/.tools/phase4-execution-state.json").resolve(),
        "original_state_path",
    )
    require(
        target.resolve() == (ROOT / "infra/.tools" / NEW_STATE).resolve(), "reconciled_state_path"
    )
    require(not target.exists(), "reconciliation_already_exists")
    raw = source.read_bytes()
    original = authenticate_failure(raw, password)
    require(record["reference"] != OLD_REFERENCE, "amended_approval_required")
    check()  # All live checks must finish before creating any continuation state.
    require(source.read_bytes() == raw, "original_journal_changed_during_preflight")
    state = {
        "manifest": digest,
        "completed": [],
        "reconciliation": {
            "originalManifestSha256": OLD_MANIFEST,
            "originalJournalSha256": OLD_JOURNAL,
            "originalJournal": original,
            "approvedHead": record["approvedHead"],
            "approvalReference": record["reference"],
            "readOnlyPreflightsPassed": True,
        },
    }
    wrapper = {
        "state": state,
        "mac": hmac.digest(journal_key(password, digest), canonical(state), "sha256").hex(),
    }
    # Exclusive creation: old journal is never rewritten; retries cannot reset budgets.
    with target.open("xb") as stream:
        stream.write(canonical(wrapper) + b"\n")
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
    verify_amendment(manifest)
    if not args.prepare_journal:
        print(json.dumps({"amendmentVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(
        args.approval is not None and args.old_approval is not None,
        "both_approval_records_required",
    )
    manifest, digest, record = approval(path, args.approval)
    previous = json.loads(args.old_approval.read_bytes())
    require(
        previous
        == {
            "manifestSha256": OLD_MANIFEST,
            "reference": OLD_REFERENCE,
            "approvedBy": "Shaheer Tariq",
            "approvedHead": OLD_HEAD,
            "gate": "production_aws",
        },
        "original_approval_binding",
    )
    read, config, _ = session(args.profile)
    password = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )["password"]
    reconcile(
        ROOT / "infra/.tools/phase4-execution-state.json",
        ROOT / "infra/.tools" / NEW_STATE,
        password,
        digest,
        record,
        lambda: live_preflights(read, config, manifest),
    )
    print(
        json.dumps(
            {
                "reconciled": True,
                "originalPreserved": True,
                "awsMutations": 0,
                "manifestSha256": digest,
                "stateFilename": NEW_STATE,
            }
        )
    )


if __name__ == "__main__":
    safe_main(main)
