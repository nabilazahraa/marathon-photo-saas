"""Staged execution of one owner-approved frozen Phase 4 manifest. Default is offline."""

from __future__ import annotations

import argparse
import hmac
import json
import secrets
import time
import urllib.request
from pathlib import Path

from phase4_contract import (
    ACCOUNT,
    API,
    DIRECTORY,
    IMAGE,
    REGION,
    ROOT,
    WEB,
    approval,
    canonical,
    operator_session,
    require,
    safe_main,
    session,
    sha,
    verify_package,
)
from phase4_diagnostics import (
    DiagnosticFailure,
    bind_failure_sink,
    bind_receipt_sink,
    diagnosed,
    operation,
    receipt,
    set_stage,
)
from phase4_launch import launch
from phase4_policy_validation import RUNTIME_ID, validate_result
from phase4_publish import gen3, publish_api, publish_frontend

PHASE4 = DIRECTORY / "phase4"
SETTINGS = (
    f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:marathon-photo/dev/ses-settings-BseFEb"
)
POLICY = "P6Phase4Release"
STAGES = [
    "prerequisites",
    "publish-api",
    "dormant",
    "migrate",
    "api",
    "frontend",
    "forwarding",
    "activate",
    "acceptance",
]


def resolve(value, refs, exports):
    if isinstance(value, list):
        return [resolve(x, refs, exports) for x in value]
    if not isinstance(value, dict):
        return value
    if set(value) == {"Ref"}:
        require(value["Ref"] in refs, "policy_reference")
        return refs[value["Ref"]]
    if set(value) == {"Fn::ImportValue"}:
        require(value["Fn::ImportValue"] in exports, "policy_import")
        return exports[value["Fn::ImportValue"]]
    if set(value) == {"Fn::GetAtt"}:
        key = ".".join(value["Fn::GetAtt"])
        require(key in refs, "policy_attribute")
        return refs[key]
    if set(value) == {"Fn::Join"}:
        return value["Fn::Join"][0].join(resolve(value["Fn::Join"][1], refs, exports))
    if set(value) == {"Fn::Sub"}:
        import re

        text = value["Fn::Sub"]
        require(isinstance(text, str), "policy_substitution")
        return re.sub(
            r"\$\{([^}]+)\}",
            lambda m: (
                str(refs[m[1]])
                if m[1] in refs
                else (_ for _ in ()).throw(ValueError("policy_substitution"))
            ),
            text,
        )
    require(not any(k.startswith("Fn::") for k in value), "unsupported_policy_intrinsic")
    return {k: resolve(v, refs, exports) for k, v in value.items()}


def sender_settings(read, config):
    value = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(SecretId=SETTINGS)[
            "SecretString"
        ]
    )
    sender = value["MARATHON_EMAIL_SENDER_ADDRESS"]
    require(
        isinstance(sender, str)
        and sender.isascii()
        and 3 <= len(sender) <= 254
        and "@" in sender
        and not any(c.isspace() for c in sender),
        "sender_settings",
    )
    require(
        value["MARATHON_SES_CONFIGURATION_SET"] == "marathon-photo-dev-login",
        "configuration_settings",
    )
    return value


def policy(manifest, sender, task=None):
    value = json.loads((PHASE4 / "operator.policy.template.json").read_bytes())
    if task is None:
        value["Statement"] = [
            s for s in value["Statement"] if s["Sid"] not in {"PrivateTaskRun", "PrivateTaskPass"}
        ]
    refs = {
        "AWS::AccountId": ACCOUNT,
        "AWS::Region": REGION,
        "AWS::Partition": "aws",
        "SenderAddress": sender,
        "Phase4ApiTaskArn": task,
    }
    return resolve(value, refs, {})


def resolved_policy_entries(read, config, manifest, sender, task=None):
    exports = {}
    cf = read.client("cloudformation", config=config)
    for page in cf.get_paginator("list_exports").paginate():
        exports.update(
            {
                e["Name"]: e["Value"]
                for e in page["Exports"]
                if e["Name"].startswith("MarathonPhotoDev:")
            }
        )
    refs = {
        "AWS::AccountId": ACCOUNT,
        "AWS::Region": REGION,
        "AWS::Partition": "aws",
        "SenderAddress": sender,
        "UploadRole66CFAE20.Arn": (
            f"arn:aws:iam::{ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Upload"
        ),
        "ApiImage65E78AF6.Arn": f"arn:aws:ecr:{REGION}:{ACCOUNT}:repository/marathon-photo-dev-api",
        "ApiLogs3D05D88B.Arn": (
            f"arn:aws:logs:{REGION}:{ACCOUNT}:log-group:MarathonPhotoDev-HostedRuntime-v1:*"
        ),
    }
    entries = [
        (("operator", POLICY), policy(manifest, sender, task)),
        (
            ("HostedExecution", "P6Phase4TaskDefinitionRead"),
            json.loads((PHASE4 / "hosted-execution-read.policy.json").read_bytes()),
        ),
        (
            ("HostedExecution", "HostedExecutionBoundary"),
            json.loads((PHASE4 / "hosted-execution-boundary.policy.json").read_bytes()),
        ),
    ]
    for stack, key in [
        ("SecurityFoundation", "RuntimeBoundary"),
        ("Application", "DemoApiRoleDefaultPolicy5BF8A044"),
        ("HostedSecurity", "TaskExecutionBoundary7AFE331D"),
        ("HostedRuntime", "TaskExecutionDefaultPolicy445A8B64"),
    ]:
        template = json.loads((PHASE4 / (stack + ".candidate.template.json")).read_bytes())
        resource = template["Resources"][key]
        identity = (stack, key)
        if (stack, key) == RUNTIME_ID[:2]:
            require(
                resource["Type"] == "AWS::IAM::ManagedPolicy"
                and resource["Properties"]["ManagedPolicyName"] == "RuntimeBoundary"
                and resource["Properties"]["Path"] == "/marathon-photo/dev/",
                "runtime_policy_identity_changed",
            )
            identity = RUNTIME_ID
        doc = resolve(resource["Properties"]["PolicyDocument"], refs, exports)
        require(
            len(canonical(doc))
            <= (6144 if template["Resources"][key]["Type"] == "AWS::IAM::ManagedPolicy" else 10240),
            "iam_document_size",
        )
        entries.append((identity, doc))
    return entries


def resolved_policies(read, config, manifest, sender, task=None):
    return [doc for _, doc in resolved_policy_entries(read, config, manifest, sender, task)]


def validate_policies(read, config, manifest, sender, task=None):
    analyzer = read.client("accessanalyzer", config=config)
    for identity, doc in resolved_policy_entries(read, config, manifest, sender, task):
        result = analyzer.validate_policy(
            policyDocument=canonical(doc).decode(), policyType="IDENTITY_POLICY"
        )
        validate_result(identity, doc, result)


def complete_iam(result, field):
    require(
        result.get("IsTruncated") is False
        and not result.get("Marker")
        and isinstance(result.get(field), list),
        "incomplete_iam_policy_listing",
    )
    return result[field]


def verify_iam(read, config, manifest, sender):
    docs = resolved_policies(read, config, manifest, sender)
    iam = read.client("iam", config=config)
    for suffix, expected in [("RuntimeBoundary", docs[3]), ("TaskExecutionBoundary", docs[5])]:
        arn = f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/" + suffix
        meta = iam.get_policy(PolicyArn=arn)["Policy"]
        actual = iam.get_policy_version(PolicyArn=arn, VersionId=meta["DefaultVersionId"])[
            "PolicyVersion"
        ]["Document"]
        require(policy_equal(actual, expected), "deployed_boundary_mismatch")
    for role_name, binding in manifest["iamVerification"].items():
        role = iam.get_role(RoleName=role_name)["Role"]
        require(
            role["PermissionsBoundary"]["PermissionsBoundaryArn"] == binding["boundaryArn"]
            and not complete_iam(
                iam.list_attached_role_policies(RoleName=role_name), "AttachedPolicies"
            ),
            "runtime_role_restriction_changed",
        )
        names = complete_iam(iam.list_role_policies(RoleName=role_name), "PolicyNames")
        require(set(names) == set(binding["policies"]), "unexpected_runtime_identity_policy")
        for name, baseline in binding["policies"].items():
            actual = iam.get_role_policy(RoleName=role_name, PolicyName=name)["PolicyDocument"]
            if name == binding["updatedPolicyName"]:
                expected = docs[4] if role_name == "MarathonPhotoDev-DemoApi" else docs[6]
                require(policy_equal(actual, expected), "deployed_identity_policy_mismatch")
            else:
                require(sha(canonical(actual)) == baseline, "unrelated_identity_policy_changed")


def policy_equal(first, second):
    def normalized(value):
        if isinstance(value, dict):
            return {k: normalized(v) for k, v in value.items() if k != "Sid"}
        if isinstance(value, list):
            return sorted((normalized(v) for v in value), key=lambda v: canonical(v))
        return value

    return canonical(normalized(first)) == canonical(normalized(second))


def ses_preflight(read, config, manifest, *, sending=False):
    ses = read.client("sesv2", config=config)
    value = ses.get_configuration_set(ConfigurationSetName="marathon-photo-dev-login")
    require(
        value["SendingOptions"]["SendingEnabled"] is sending
        and set(value["SuppressionOptions"]["SuppressedReasons"]) == {"BOUNCE", "COMPLAINT"}
        and value["DeliveryOptions"]["TlsPolicy"] == "REQUIRE",
        "ses_safety_configuration",
    )
    alarms = read.client("cloudwatch", config=config).describe_alarms(
        AlarmNames=manifest["sesAlarmNames"]
    )["MetricAlarms"]
    require(
        len(alarms) == 4 and all(a["StateValue"] != "ALARM" for a in alarms), "ses_monitoring_alarm"
    )


def principal_order(document):
    """IAM returns a trust policy's principal list in any order; compare it sorted."""
    document = json.loads(json.dumps(document))
    for statement in (
        document.get("Statement") if isinstance(document.get("Statement"), list) else []
    ):
        principal = statement.get("Principal") if isinstance(statement, dict) else None
        if isinstance(principal, dict) and isinstance(principal.get("AWS"), list):
            principal["AWS"] = sorted(principal["AWS"])
    return document


def install(read, config, manifest, sender, task=None):
    iam = read.client("iam", config=config)
    current = iam.get_role(RoleName="MarathonPhotoDevDeploymentOperator")["Role"]
    require(
        "PermissionsBoundary" not in current
        and sha(canonical(principal_order(current["AssumeRolePolicyDocument"])))
        == manifest["prerequisites"]["operatorTrustSha256"],
        "operator_role_baseline",
    )
    names = complete_iam(iam.list_role_policies(RoleName=current["RoleName"]), "PolicyNames")
    require(
        set(names)
        in [
            set(manifest["prerequisites"]["existingOperatorPolicies"]),
            set(manifest["prerequisites"]["existingOperatorPolicies"]) | {POLICY},
        ],
        "unexpected_operator_policy",
    )
    attached = complete_iam(
        iam.list_attached_role_policies(RoleName=current["RoleName"]), "AttachedPolicies"
    )
    require(not attached, "unexpected_operator_attachment")
    size = 0
    for name, expected in manifest["prerequisites"]["existingOperatorPolicies"].items():
        doc = iam.get_role_policy(RoleName=current["RoleName"], PolicyName=name)["PolicyDocument"]
        require(sha(canonical(doc)) == expected, "operator_policy_baseline")
        size += len(canonical(doc))
    new = policy(manifest, sender, task)
    if POLICY in names:
        present = iam.get_role_policy(RoleName=current["RoleName"], PolicyName=POLICY)[
            "PolicyDocument"
        ]
        allowed = {canonical(policy(manifest, sender)), canonical(new)}
        if "amendmentR4" in manifest:
            from phase4_reconcile_r4 import prior_operator_policy

            allowed.add(canonical(prior_operator_policy(sender)))
        require(
            canonical(present) in allowed,
            "unexpected_existing_release_policy",
        )
    require(size + len(canonical(new)) <= 10240, "operator_aggregate_policy_size")
    validate_policies(read, config, manifest, sender, task)
    if task is None:
        hosted_names = complete_iam(
            iam.list_role_policies(RoleName="MarathonPhotoDev-HostedExecution"), "PolicyNames"
        )
        if "P6Phase4TaskDefinitionRead" in hosted_names:
            existing_read = iam.get_role_policy(
                RoleName="MarathonPhotoDev-HostedExecution",
                PolicyName="P6Phase4TaskDefinitionRead",
            )["PolicyDocument"]
            require(
                policy_equal(
                    existing_read,
                    json.loads((PHASE4 / "hosted-execution-read.policy.json").read_bytes()),
                ),
                "existing_hosted_read_policy_conflict",
            )
        boundary = manifest["prerequisites"]["hostedBoundaryArn"]
        meta = iam.get_policy(PolicyArn=boundary)["Policy"]
        document = iam.get_policy_version(PolicyArn=boundary, VersionId=meta["DefaultVersionId"])[
            "PolicyVersion"
        ]["Document"]
        target = json.loads((PHASE4 / "hosted-execution-boundary.policy.json").read_bytes())
        require(
            sha(canonical(document))
            in {manifest["prerequisites"]["hostedBoundaryBeforeSha256"], sha(canonical(target))},
            "hosted_boundary_baseline",
        )
        if canonical(document) != canonical(target):
            versions = complete_iam(iam.list_policy_versions(PolicyArn=boundary), "Versions")
            if len(versions) == 5:
                old = min(
                    (v for v in versions if not v["IsDefaultVersion"]),
                    key=lambda v: v["CreateDate"],
                )
                iam.delete_policy_version(PolicyArn=boundary, VersionId=old["VersionId"])
            iam.create_policy_version(
                PolicyArn=boundary, PolicyDocument=canonical(target).decode(), SetAsDefault=True
            )
        iam.put_role_policy(
            RoleName="MarathonPhotoDev-HostedExecution",
            PolicyName="P6Phase4TaskDefinitionRead",
            PolicyDocument=(PHASE4 / "hosted-execution-read.policy.json").read_text(),
        )
    iam.put_role_policy(
        RoleName=current["RoleName"], PolicyName=POLICY, PolicyDocument=canonical(new).decode()
    )


def run_prerequisites(read, config, manifest, sender, state, path, key):
    try:
        with operation("prerequisites.pipeline"):
            pipeline(read, config, manifest)
        with operation("prerequisites.install"):
            install(read, config, manifest, sender)
        with operation("prerequisites.pipeline"):
            pipeline(read, config, manifest)
    except DiagnosticFailure as error:
        state["failure"] = error.report()
        # Preserve the original diagnostic even if this local write fails.
        try:
            save(path, state, key)
        except Exception:
            pass
        raise


@diagnosed("cloudformation.update")
def stack_update(client, manifest, name, updates, reference):
    binding = manifest["stacks"][name]
    current = client.describe_stacks(StackName=binding["id"])["Stacks"][0]
    require(
        current["StackStatus"]
        in {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"},
        "stack_not_stable",
    )
    require(current.get("RoleARN") == binding["roleArn"], "stack_execution_role_changed")
    existing = client.get_template(StackName=binding["id"], TemplateStage="Original")[
        "TemplateBody"
    ]
    if isinstance(existing, str):
        existing = json.loads(existing)
    candidate = (PHASE4 / (name + ".candidate.template.json")).read_bytes()
    require(
        sha(canonical(existing) + b"\n") in {binding["baselineSha256"], sha(candidate)},
        "stack_template_baseline",
    )
    template = json.loads(candidate)
    old = {p["ParameterKey"] for p in current["Parameters"]}
    parameters = []
    for key, definition in template.get("Parameters", {}).items():
        if key in updates:
            parameters.append({"ParameterKey": key, "ParameterValue": str(updates[key])})
        elif key in old:
            parameters.append({"ParameterKey": key, "UsePreviousValue": True})
        else:
            require("Default" in definition, "new_parameter_value_required")
    change_name = "p6-phase4-" + name.lower() + "-" + secrets.token_hex(4)
    request = {
        "StackName": binding["id"],
        "ChangeSetName": change_name,
        "ChangeSetType": "UPDATE",
        "TemplateBody": candidate.decode(),
        "Parameters": parameters,
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
        "ClientToken": reference + "-" + secrets.token_hex(4),
    }
    if binding["roleArn"]:
        request["RoleARN"] = binding["roleArn"]
    receipt({"changeSetStack": name, "pendingChangeSetName": change_name})
    result = client.create_change_set(**request)
    receipt({"changeSetId": result["Id"]})
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            change = client.describe_change_set(StackName=binding["id"], ChangeSetName=result["Id"])
            if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
                break
            time.sleep(3)
        if (
            change["Status"] == "FAILED"
            and sha(canonical(existing) + b"\n") == sha(candidate)
            and any(
                text in change.get("StatusReason", "")
                for text in ["didn't contain changes", "No updates are to be performed"]
            )
        ):
            client.delete_change_set(StackName=binding["id"], ChangeSetName=result["Id"])
            return
        require(
            change["Status"] == "CREATE_COMPLETE"
            and change["ExecutionStatus"] == "AVAILABLE"
            and not change.get("NextToken"),
            "change_set_not_executable",
        )
        allowed = set(binding["changedLogicalIds"])
        for item in change.get("Changes", []):
            resource = item["ResourceChange"]
            require(
                resource["Action"] == "Modify" and resource["LogicalResourceId"] in allowed,
                "unexpected_resource_change",
            )
            require(
                resource.get("Replacement", "False") == "False"
                or name == "HostedRuntime"
                and resource["LogicalResourceId"] == "ApiTask"
                and resource["Replacement"] in {"True", "Conditional"},
                "unexpected_resource_replacement",
            )
        require(change.get("Changes"), "empty_change_set")
        client.execute_change_set(
            StackName=binding["id"],
            ChangeSetName=result["Id"],
            RetainExceptOnCreate=False,
            ClientRequestToken=reference + "-" + secrets.token_hex(4),
        )
        deadline = time.monotonic() + 900
        while time.monotonic() < deadline:
            status = client.describe_stacks(StackName=binding["id"])["Stacks"][0]
            state = status["StackStatus"]
            execution = client.describe_change_set(
                StackName=binding["id"], ChangeSetName=result["Id"]
            )["ExecutionStatus"]
            if state == "UPDATE_COMPLETE" and execution == "EXECUTE_COMPLETE":
                body = client.get_template(StackName=binding["id"], TemplateStage="Original")[
                    "TemplateBody"
                ]
                if isinstance(body, str):
                    body = json.loads(body)
                require(sha(canonical(body) + b"\n") == sha(candidate), "updated_template_mismatch")
                actual = {p["ParameterKey"]: p["ParameterValue"] for p in status["Parameters"]}
                require(
                    all(
                        actual.get(k)
                        == ("****" if template["Parameters"][k].get("NoEcho") else str(v))
                        for k, v in updates.items()
                    ),
                    "updated_parameters_mismatch",
                )
                return
            require(
                state
                in {"UPDATE_IN_PROGRESS", "UPDATE_COMPLETE_CLEANUP_IN_PROGRESS", "UPDATE_COMPLETE"},
                "stack_update_failed_inspect_without_retry",
            )
            time.sleep(5)
        raise ValueError("stack_update_deadline")
    except BaseException:
        # Do not delete/cancel an executing stack or initiate an unreviewed retry.
        raise


def pipeline(read, config, manifest):
    client = read.client("lambda", config=config)
    for name, expected in manifest["pipeline"].items():
        if name == "mappings":
            continue
        d = client.get_function_configuration(FunctionName=name)
        value = {
            k: d.get(k)
            for k in [
                "FunctionArn",
                "CodeSha256",
                "Role",
                "Runtime",
                "Handler",
                "MemorySize",
                "Timeout",
                "Environment",
                "Layers",
                "Architectures",
            ]
        }
        require(
            sha(canonical(value)) == expected["configurationSha256"],
            "processing_configuration_changed",
        )
    actual = client.list_event_source_mappings(FunctionName="marathon-photo-dev-worker")[
        "EventSourceMappings"
    ]
    actual = [{k: m[k] for k in ["UUID", "State", "EventSourceArn", "FunctionArn"]} for m in actual]
    require(actual == manifest["pipeline"]["mappings"], "processing_mapping_changed")


@diagnosed("http.health")
def health():
    for url in [API + "/health/live", API + "/health/ready", WEB + "/"]:
        with urllib.request.urlopen(url, timeout=15) as response:
            require(response.status == 200, "application_health_failed")


def journal(path, digest, key):
    if not path.exists():
        return {"manifest": digest, "completed": []}
    wrapper = json.loads(path.read_bytes())
    require(
        hmac.compare_digest(
            hmac.digest(key, canonical(wrapper["state"]), "sha256").hex(), wrapper["mac"]
        )
        and wrapper["state"]["manifest"] == digest,
        "execution_journal_binding",
    )
    return wrapper["state"]


def save(path, state, key):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(
        canonical({"state": state, "mac": hmac.digest(key, canonical(state), "sha256").hex()})
        + b"\n"
    )


def begin_stage(state, stage):
    require(
        not state.get("attempting") or stage in {"rollback", "cleanup-permissions"},
        "unfinished_stage_inspect_without_retry",
    )
    state["attempting"] = stage


def candidate_applied(client, manifest, name):
    body = client.get_template(StackName=manifest["stacks"][name]["id"], TemplateStage="Original")[
        "TemplateBody"
    ]
    if isinstance(body, str):
        body = json.loads(body)
    digest = sha(canonical(body) + b"\n")
    candidate = sha((PHASE4 / (name + ".candidate.template.json")).read_bytes())
    require(
        digest in {candidate, manifest["stacks"][name]["baselineSha256"]},
        "rollback_template_not_reviewed",
    )
    return digest == candidate


DORMANT_STACKS = [
    "SecurityFoundation",
    "Application",
    "HostedSecurity",
    "Ses",
    "HostedRuntime",
    "HostedWebSessions",
]


def dormant_pending(client, manifest, state, sender):
    applied = state.get("dormantApplied", [])
    require(
        isinstance(applied, list) and applied == DORMANT_STACKS[: len(applied)],
        "dormant_applied_prefix",
    )
    for name in applied:
        binding = manifest["stacks"][name]
        current = client.describe_stacks(StackName=binding["id"])["Stacks"][0]
        require(
            current["StackStatus"] == "UPDATE_COMPLETE"
            and current.get("RoleARN") == binding["roleArn"]
            and candidate_applied(client, manifest, name),
            "completed_dormant_stack_changed",
        )
        if name in {"SecurityFoundation", "Application"}:
            template = json.loads((PHASE4 / (name + ".candidate.template.json")).read_bytes())
            params = {p["ParameterKey"]: p["ParameterValue"] for p in current["Parameters"]}
            expected = "****" if template["Parameters"]["SenderAddress"].get("NoEcho") else sender
            require(params.get("SenderAddress") == expected, "completed_dormant_parameter_changed")
    return DORMANT_STACKS[len(applied) :]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=PHASE4 / "operation.json")
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--profile", default="marathon-dev")
    parser.add_argument(
        "--artifacts", type=Path, default=ROOT / "infra/.tools/phase4-artifacts-47919628465"
    )
    parser.add_argument(
        "--state", type=Path, default=ROOT / "infra/.tools/phase4-execution-state.json"
    )
    parser.add_argument("--stage", choices=STAGES + ["rollback", "cleanup-permissions"])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    set_stage(args.stage or "offline")
    if not args.execute:
        _, digest = verify_package(args.manifest)
        print(json.dumps({"packageVerified": True, "manifestSha256": digest, "awsCalls": 0}))
        return
    require(
        args.approval is not None and args.stage is not None, "recorded_grouped_approval_required"
    )
    manifest, digest, record = approval(args.manifest, args.approval)
    require(
        args.state.resolve().is_relative_to((ROOT / "infra/.tools").resolve()), "private_state_path"
    )
    base = session(args.profile)
    read, config, _ = base
    bootstrap = json.loads(
        read.client("secretsmanager", config=config).get_secret_value(
            SecretId=manifest["privateTasks"]["bootstrapSecretArn"]
        )["SecretString"]
    )
    key = hmac.digest(
        bootstrap["password"].encode(), b"P6_PHASE4_JOURNAL|" + digest.encode(), "sha256"
    )
    state = journal(args.state, digest, key)
    from phase4_reconcile_r3 import require_reconciled

    require_reconciled(manifest, args.state, state, record)
    settings = sender_settings(read, config)
    sender = settings["MARATHON_EMAIL_SENDER_ADDRESS"]
    stage = args.stage
    if stage == "dormant" and "amendmentR6" in manifest:
        require(state.get("logsPermissionApplied") is True, "logs_permission_required")
    if stage == "dormant" and "amendmentR4" in manifest:
        from phase4_reconcile_r4 import verify_permission

        require(state.get("bootstrapPermissionApplied") is True, "bootstrap_permission_required")
        verify_permission(read, config, manifest, sender)
    require(
        state.get("recoveryRestriction") != "rollback-only"
        or stage in {"rollback", "cleanup-permissions"},
        "recovery_rollback_only",
    )
    require(
        stage not in state["completed"]
        or stage == "cleanup-permissions"
        and "rollback" in state["completed"],
        "stage_already_completed",
    )
    if stage in STAGES:
        require(state["completed"] == STAGES[: STAGES.index(stage)], "stage_order")
    if stage == "prerequisites":
        with operation("prerequisites.journal"):
            begin_stage(state, stage)
            save(args.state, state, key)
    else:
        begin_stage(state, stage)
        save(args.state, state, key)

    def diagnostic_sink(report):
        state["failure"] = report
        save(args.state, state, key)

    bind_failure_sink(diagnostic_sink)

    def provider_receipt(values):
        state.update(values)
        save(args.state, state, key)

    bind_receipt_sink(provider_receipt)

    def private(mode, **options):
        require(state.get("privateRuns", 0) < 6, "private_task_budget_exhausted")
        state["privateRuns"] = state.get("privateRuns", 0) + 1
        save(args.state, state, key)

        def receipt(values):
            state.update(values)
            save(args.state, state, key)

        return launch(
            deploy,
            read,
            config,
            manifest,
            digest,
            record,
            mode,
            state["apiTaskArn"],
            receipt=receipt,
            **options,
        )

    if stage != "prerequisites":
        pipeline(read, config, manifest)
    if stage == "prerequisites":
        run_prerequisites(read, config, manifest, sender, state, args.state, key)
    elif stage == "acceptance":
        require(
            state.get("otpFlowPassed") is True and args.evidence is not None,
            "hosted_otp_evidence_required",
        )
        evidence = json.loads(args.evidence.read_bytes())
        require(
            evidence == {"syntheticRegistrationEmailRemoved": True, "syntheticFixtureOnly": True},
            "synthetic_cleanup_attestation_required",
        )
        health()
        state["hostedOtpAccepted"] = True
    elif stage == "cleanup-permissions":
        require(
            "activate" in state["completed"]
            and state.get("hostedOtpAccepted") is True
            or "rollback" in state["completed"],
            "hosted_acceptance_required_before_cleanup",
        )
        read.client("iam", config=config).delete_role_policy(
            RoleName="MarathonPhotoDevDeploymentOperator", PolicyName=POLICY
        )
    else:
        if stage == "rollback":
            # The same grouped decision covers reinstalling the exact temporary
            # permission document if it was removed after successful acceptance.
            install(read, config, manifest, sender, state.get("apiTaskArn"))
        deploy, config = operator_session(args.profile, base)
        cf = deploy.client("cloudformation", config=config)
        if stage == "publish-api":
            require(state.get("publicationAttempts", 0) < 3, "publication_attempt_budget")
            state["publicationAttempts"] = state.get("publicationAttempts", 0) + 1
            save(args.state, state, key)
            publish_api(
                deploy.client("ecr", config=config),
                args.artifacts / "api",
                manifest["artifacts"]["api"],
            )
        elif stage == "dormant":
            proxy = settings.get("MARATHON_PARTICIPANT_PROXY_SECRET") or secrets.token_urlsafe(48)
            require(len(proxy) == 64, "proxy_secret_format")
            values = {"SenderAddress": sender}
            for name in dormant_pending(cf, manifest, state, sender):
                params = dict(values) if name in {"SecurityFoundation", "Application"} else {}
                if name == "Ses":
                    params.update(
                        ParticipantProxySecret=proxy,
                        SendingEnabled="false",
                        DeploymentApprovalReference=record["reference"],
                    )
                if name == "HostedRuntime":
                    params.update(
                        Phase4ApiImageDigest=IMAGE,
                        Phase4ActivateApi="false",
                        Phase4PreviousApiTaskArn=manifest["rollback"]["apiTaskArn"],
                        ParticipantWebOrigin=WEB,
                    )
                if name == "HostedWebSessions":
                    params.update(ParticipantProxySecret=proxy, ParticipantForwardedHops="1")
                stack_update(cf, manifest, name, params, record["reference"])
                state.setdefault("dormantApplied", []).append(name)
                save(args.state, state, key)
            resources = cf.list_stack_resources(
                StackName=manifest["stacks"]["HostedRuntime"]["id"]
            )["StackResourceSummaries"]
            state["apiTaskArn"] = next(
                r["PhysicalResourceId"] for r in resources if r["LogicalResourceId"] == "ApiTask"
            )
            definition = deploy.client("ecs", config=config).describe_task_definition(
                taskDefinition=state["apiTaskArn"]
            )["taskDefinition"]
            require(
                definition["containerDefinitions"][0]["image"].endswith("@" + IMAGE),
                "registered_api_image",
            )
            save(args.state, state, key)
            current = deploy.client("ecs", config=config).describe_services(
                cluster="marathon-photo-dev", services=["marathon-photo-dev-api"]
            )["services"][0]
            require(
                current["taskDefinition"] == manifest["rollback"]["apiTaskArn"],
                "dormant_service_moved",
            )
            install(read, config, manifest, sender, state["apiTaskArn"])
        elif stage == "migrate":
            private("migrate")
        elif stage == "api":
            stack_update(
                cf, manifest, "HostedRuntime", {"Phase4ActivateApi": "true"}, record["reference"]
            )
            health()
        elif stage == "frontend":
            aliases = gen3(
                deploy,
                "list-aliases",
                {"AppName": "marathon-photo-dev-web", "EnvironmentName": "production"},
            )["Aliases"]
            require(
                any(
                    a.get("Type") == "ENVIRONMENT"
                    and a["RoutingConfig"]
                    == [
                        {
                            "DeploymentId": manifest["rollback"]["frontendDeploymentId"],
                            "Weight": 100,
                        }
                    ]
                    for a in aliases
                ),
                "frontend_rollback_baseline",
            )
            result = publish_frontend(
                deploy,
                args.artifacts / "frontend/frontend-build.tar",
                manifest["artifacts"]["frontend"]["filesSha256"]["frontend-build.tar"],
                manifest["artifacts"]["frontendZipSha256"],
            )
            state["frontendDeploymentId"] = result["deploymentId"]
            save(args.state, state, key)
            wait_frontend(deploy, state["frontendDeploymentId"])
            health()
        elif stage == "forwarding":
            # Try a different bounded value only if the previous probe failed.
            # A new prebuilt deployment applies that config; source is never rebuilt.
            for hops in range(1, 6):
                if hops > 1:
                    stack_update(
                        cf,
                        manifest,
                        "HostedWebSessions",
                        {"ParticipantForwardedHops": str(hops)},
                        record["reference"],
                    )
                    result = publish_frontend(
                        deploy,
                        args.artifacts / "frontend/frontend-build.tar",
                        manifest["artifacts"]["frontend"]["filesSha256"]["frontend-build.tar"],
                        manifest["artifacts"]["frontendZipSha256"],
                    )
                    state["frontendDeploymentId"] = result["deploymentId"]
                    save(args.state, state, key)
                    wait_frontend(deploy, result["deploymentId"])
                try:
                    private("forwarding", hops=hops)
                except ValueError as error:
                    # Only a completed unsuccessful probe may advance the bounded
                    # measurement. Timeouts/authority/cleanup errors never retry.
                    if str(error) != "forwarded_source_unproven":
                        raise
                else:
                    state["verifiedHops"] = hops
                    break
            require("verifiedHops" in state, "forwarding_not_verified")
        elif stage == "activate":
            require(state.get("verifiedHops") in range(1, 6), "forwarding_not_verified")
            health()
            verify_iam(read, config, manifest, sender)
            ses_preflight(read, config, manifest)
            ses = read.client("sesv2", config=config)
            identity = ses.get_email_identity(EmailIdentity=sender)
            require(identity["VerifiedForSendingStatus"] is True, "verified_sender_required")
            require(
                identity.get("ConfigurationSetName") in {None, "marathon-photo-dev-login"},
                "sender_default_belongs_to_another_configuration",
            )
            state["identityPrior"] = {
                "configuration": identity.get("ConfigurationSetName"),
                "forwarding": identity.get("FeedbackForwardingStatus", True),
            }
            save(args.state, state, key)
            api = deploy.client("sesv2", config=config)
            api.put_email_identity_configuration_set_attributes(
                EmailIdentity=sender, ConfigurationSetName="marathon-photo-dev-login"
            )
            api.put_email_identity_feedback_attributes(
                EmailIdentity=sender, EmailForwardingEnabled=False
            )
            stack_update(
                cf,
                manifest,
                "Ses",
                {"SendingEnabled": "true", "DeploymentApprovalReference": record["reference"]},
                record["reference"],
            )
            require(
                ses.get_configuration_set(ConfigurationSetName="marathon-photo-dev-login")[
                    "SendingOptions"
                ]["SendingEnabled"]
                is True,
                "sending_activation_readback",
            )
            ses_preflight(read, config, manifest, sending=True)
            health()
        elif stage == "rollback":
            if candidate_applied(cf, manifest, "Ses"):
                stack_update(cf, manifest, "Ses", {"SendingEnabled": "false"}, record["reference"])
            if candidate_applied(cf, manifest, "HostedRuntime"):
                stack_update(
                    cf,
                    manifest,
                    "HostedRuntime",
                    {"Phase4ActivateApi": "false"},
                    record["reference"],
                )
            gen3(
                deploy,
                "update-alias-routing",
                {
                    "AppName": "marathon-photo-dev-web",
                    "EnvironmentName": "production",
                    "AliasName": "production",
                    "RoutingConfig": [
                        {
                            "DeploymentId": manifest["rollback"]["frontendDeploymentId"],
                            "Weight": 100,
                        }
                    ],
                    "GradualRolloutConfig": {"PresetConfig": {"Preset": "ALL_AT_ONCE"}},
                },
            )
            wait_routing(deploy, manifest["rollback"]["frontendDeploymentId"])
            restored_service = deploy.client("ecs", config=config).describe_services(
                cluster="marathon-photo-dev", services=["marathon-photo-dev-api"]
            )
            require(
                not restored_service.get("failures")
                and len(restored_service["services"]) == 1
                and restored_service["services"][0]["taskDefinition"]
                == manifest["rollback"]["apiTaskArn"],
                "rollback_api_readback",
            )
            require(
                read.client("sesv2", config=config).get_configuration_set(
                    ConfigurationSetName="marathon-photo-dev-login"
                )["SendingOptions"]["SendingEnabled"]
                is False,
                "rollback_sending_readback",
            )
            if "identityPrior" in state:
                ses = deploy.client("sesv2", config=config)
                prior = state["identityPrior"]
                params = {"EmailIdentity": sender}
                if prior["configuration"] is not None:
                    params["ConfigurationSetName"] = prior["configuration"]
                ses.put_email_identity_configuration_set_attributes(**params)
                ses.put_email_identity_feedback_attributes(
                    EmailIdentity=sender, EmailForwardingEnabled=prior["forwarding"]
                )
                actual = read.client("sesv2", config=config).get_email_identity(
                    EmailIdentity=sender
                )
                require(
                    actual.get("ConfigurationSetName") == prior["configuration"]
                    and actual.get("FeedbackForwardingStatus", True) == prior["forwarding"],
                    "rollback_identity_readback",
                )
            health()
    if stage != "prerequisites":
        pipeline(read, config, manifest)
    state["completed"].append(stage)
    state.pop("attempting", None)
    state.pop("failure", None)
    save(args.state, state, key)
    print(json.dumps({"stageCompleted": stage, "manifestSha256": digest}))


def wait_routing(deploy, identifier):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        result = gen3(
            deploy,
            "list-aliases",
            {"AppName": "marathon-photo-dev-web", "EnvironmentName": "production"},
        )
        require(not result.get("NextToken"), "incomplete_frontend_routing")
        if any(
            a.get("Type") == "ENVIRONMENT"
            and a.get("RoutingConfig") == [{"DeploymentId": identifier, "Weight": 100}]
            for a in result["Aliases"]
        ):
            return
        time.sleep(3)
    raise ValueError("rollback_frontend_readback")


def wait_frontend(deploy, identifier):
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        value = gen3(
            deploy,
            "get-deployment",
            {
                "AppName": "marathon-photo-dev-web",
                "EnvironmentName": "production",
                "DeploymentId": identifier,
            },
        )
        if value["Status"] == "SUCCEEDED":
            require(
                value["SourceConfig"]["ManualUploadSource"]["SourceType"] == "PREBUILT_ARTIFACT",
                "frontend_source_type",
            )
            aliases = gen3(
                deploy,
                "list-aliases",
                {"AppName": "marathon-photo-dev-web", "EnvironmentName": "production"},
            )["Aliases"]
            if any(
                a.get("Type") == "ENVIRONMENT"
                and a.get("RoutingConfig") == [{"DeploymentId": identifier, "Weight": 100}]
                for a in aliases
            ):
                return
        require(
            value["Status"] in {"QUEUED", "IN_PROGRESS", "SUCCEEDED"}, "frontend_deployment_failed"
        )
        time.sleep(5)
    raise ValueError("frontend_deployment_deadline")


if __name__ == "__main__":
    safe_main(main)
