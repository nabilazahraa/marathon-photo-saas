"""Freeze the review package from already captured read-only metadata; no AWS calls."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from phase4_contract import ACCOUNT, DIRECTORY, REGION, ROOT, canonical, sha


def freeze(metadata_directory, artifact_evidence, output):
    metadata = json.loads((metadata_directory / "metadata.private.json").read_bytes())
    artifact = json.loads(artifact_evidence.read_bytes())
    source = json.loads((metadata_directory / "source-binding.json").read_bytes())
    prep = json.loads((output / "preparation.json").read_bytes())
    boundary = json.loads(
        (
            ROOT / "infra/.tools/phase4-baseline/MarathonPhotoDev-HostedExecution.private.json"
        ).read_bytes()
    )["boundary"]
    action = {
        "Effect": "Allow",
        "Action": "ecs:DescribeTaskDefinition",
        "Resource": "*",
        "Condition": {"StringEquals": {"aws:RequestedRegion": REGION}},
    }
    read_policy = {
        "Version": "2012-10-17",
        "Statement": [dict(action, Sid="Phase4TaskDefinitionRead")],
    }
    after = copy.deepcopy(boundary["document"])
    after["Statement"].append(dict(action, Sid="Phase4TaskDefinitionRead"))
    (output / "hosted-execution-read.policy.json").write_bytes(canonical(read_policy) + b"\n")
    (output / "hosted-execution-boundary.policy.json").write_bytes(canonical(after) + b"\n")
    stacks = {}
    for name, binding in metadata["stacks"].items():
        baseline = prep["baselineCanonicalSha256"].get(name)
        if name == "Ses":
            original = json.loads(
                (
                    ROOT.parent / "p4-006-ses/infra/cdk.out/ses/MarathonPhotoDevSes.template.json"
                ).read_bytes()
            )
            baseline = sha(canonical(original) + b"\n")
        stacks[name] = {
            "id": binding["id"],
            "roleArn": binding["roleArn"],
            "baselineSha256": baseline,
            "changedLogicalIds": prep["resourceChanges"][name]["changed"]
            + (["LoginConfiguration"] if name == "Ses" else []),
        }
    # Resolve the existing SES configuration logical ID without assumptions.
    ses = json.loads((output / "Ses.candidate.template.json").read_bytes())
    stacks["Ses"]["changedLogicalIds"] = [
        "RuntimeSettings",
        next(k for k, v in ses["Resources"].items() if v["Type"] == "AWS::SES::ConfigurationSet"),
    ]
    region = {"StringEquals": {"aws:RequestedRegion": REGION}}

    def arn(service, resource):
        return f"arn:aws:{service}:{REGION}:{ACCOUNT}:{resource}"

    def role(name):
        return f"arn:aws:iam::{ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-{name}"

    def statement(sid, actions, resources, condition=None):
        return dict(
            Sid=sid,
            Effect="Allow",
            Action=actions,
            Resource=resources,
            **({"Condition": condition} if condition else {}),
        )

    stack_ids = [v["id"] for v in stacks.values()]
    env = arn("amplifygen3", "app/marathon-photo-dev-web/environment/production")
    statements = [
        statement(
            "ReviewedStackUpdates",
            [
                "cloudformation:CreateChangeSet",
                "cloudformation:DescribeChangeSet",
                "cloudformation:ExecuteChangeSet",
                "cloudformation:DeleteChangeSet",
                "cloudformation:DescribeStacks",
                "cloudformation:GetTemplate",
                "cloudformation:ListStackResources",
            ],
            stack_ids,
            region,
        ),
        statement(
            "ExistingCloudFormationRoles",
            "iam:PassRole",
            sorted({v["roleArn"] for v in stacks.values() if v["roleArn"]}),
            {"StringEquals": {"iam:PassedToService": "cloudformation.amazonaws.com"}},
        ),
        statement(
            "TwoExistingBoundaries",
            [
                "iam:GetPolicy",
                "iam:GetPolicyVersion",
                "iam:ListPolicyVersions",
                "iam:CreatePolicyVersion",
                "iam:DeletePolicyVersion",
                "iam:SetDefaultPolicyVersion",
            ],
            [
                f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/" + x
                for x in ["RuntimeBoundary", "TaskExecutionBoundary"]
            ],
        ),
        statement(
            "ExactImagePublication",
            [
                "ecr:DescribeRepositories",
                "ecr:BatchCheckLayerAvailability",
                "ecr:InitiateLayerUpload",
                "ecr:UploadLayerPart",
                "ecr:CompleteLayerUpload",
                "ecr:PutImage",
                "ecr:BatchGetImage",
            ],
            arn("ecr", "repository/marathon-photo-dev-api"),
            region,
        ),
        statement("TaskDefinitionMetadata", "ecs:DescribeTaskDefinition", "*", region),
        statement(
            "PrivateTaskRun",
            "ecs:RunTask",
            {"Ref": "Phase4ApiTaskArn"},
            {
                "ArnEquals": {"ecs:cluster": arn("ecs", "cluster/marathon-photo-dev")},
                "Bool": {"ecs:enable-execute-command": "false"},
                "StringEquals": {"aws:RequestedRegion": REGION},
            },
        ),
        statement(
            "PrivateTaskPass",
            "iam:PassRole",
            [role("Initializer"), role("TaskExecution")],
            {"StringEquals": {"iam:PassedToService": "ecs-tasks.amazonaws.com"}},
        ),
        statement(
            "PrivateTaskLifecycle",
            ["ecs:DescribeTasks", "ecs:StopTask"],
            arn("ecs", "task/marathon-photo-dev/*"),
            region,
        ),
        statement(
            "ExistingServiceRead",
            "ecs:DescribeServices",
            arn("ecs", "service/marathon-photo-dev/marathon-photo-dev-api"),
            region,
        ),
        statement(
            "OperatorFixedOutput",
            "logs:GetLogEvents",
            arn("logs", "log-group:MarathonPhotoDev-HostedRuntime-v1:log-stream:runtime/api/*"),
            region,
        ),
        statement(
            "ExistingFrontendApp",
            ["amplifygen3:GetApp", "amplifygen3:ListEnvironments"],
            arn("amplifygen3", "app/marathon-photo-dev-web"),
            region,
        ),
        statement(
            "ProductionFrontend",
            [
                "amplifygen3:GetEnvironment",
                "amplifygen3:ListEnvironmentVariables",
                "amplifygen3:ListAliases",
                "amplifygen3:CreateDeployment",
                "amplifygen3:ListDeploymentsForEnvironment",
            ],
            env,
            region,
        ),
        statement("DeploymentRead", "amplifygen3:GetDeployment", env + "/deployment/*", region),
        statement(
            "ProductionRollback",
            "amplifygen3:UpdateAliasRouting",
            env + "/alias/production",
            region,
        ),
        statement(
            "FrontendSourceTransfer",
            ["amplifygen3:CreateSourceUpload", "amplifygen3:GetSourceUpload"],
            "*",
            region,
        ),
        statement(
            "VerifiedSenderConfiguration",
            [
                "ses:PutEmailIdentityConfigurationSetAttributes",
                "ses:PutEmailIdentityFeedbackAttributes",
            ],
            {"Fn::Sub": f"arn:aws:ses:{REGION}:{ACCOUNT}:identity/${{SenderAddress}}"},
            region,
        ),
        statement(
            "PrivateFeedbackHandling",
            [
                "sqs:ReceiveMessage",
                "sqs:DeleteMessage",
                "sqs:ChangeMessageVisibility",
                "sqs:GetQueueAttributes",
            ],
            arn("sqs", "marathon-photo-dev-ses-feedback"),
            region,
        ),
        {
            "Sid": "NoUnrelatedMutation",
            "Effect": "Deny",
            "Action": [
                "lambda:InvokeFunction",
                "lambda:UpdateFunctionCode",
                "lambda:UpdateFunctionConfiguration",
                "lambda:UpdateEventSourceMapping",
                "route53:ChangeResourceRecordSets",
                "ses:PutAccountDetails",
                "ses:SendEmail",
                "ses:SendRawEmail",
                "ses:SendBulkEmail",
                "ses:SendTemplatedEmail",
                "ses:SendBulkTemplatedEmail",
                "amplifygen3:CreateApp",
                "amplifygen3:CreateEnvironment",
                "amplifygen3:DeleteBackendFromApp",
                "amplifygen3:UpdateApp",
                "amplifygen3:UpdateEnvironment",
            ],
            "Resource": "*",
        },
    ]
    (output / "operator.policy.template.json").write_bytes(
        canonical({"Version": "2012-10-17", "Statement": statements}) + b"\n"
    )
    api_env = {
        x["name"]: x["value"]
        for x in metadata["tasks"]["ApiTask"]["containerDefinitions"][0]["environment"]
    }
    init_env = {
        x["name"]: x["value"]
        for x in metadata["tasks"]["InitializeTask"]["containerDefinitions"][0]["environment"]
    }
    aliases = json.loads((metadata_directory / "aliases.private.json").read_bytes())["Aliases"]
    previous = next(
        a
        for a in aliases
        if a["Type"] == "ENVIRONMENT" and a["Url"] == "https://marathon-photo-dev-web.amplify.app"
    )["RoutingConfig"]
    assert len(previous) == 1 and previous[0]["Weight"] == 100
    manifest = {
        "operationId": "P6-001-HOSTED-PHASE4-20261208",
        "status": "READY_FOR_REVIEW_NOT_APPROVED",
        "account": ACCOUNT,
        "region": REGION,
        "applicationSourceSha": "ba196f696d20f092024ed5a1fff34964c851cf1c",
        "carriedEvidence": {
            "preparationHead": "4b1cc9fca8999818eb55752ea90ee61546d97820",
            "checksRun": 47919628434,
            "artifactRun": 47919628465,
            "independentSecurity": "PASS at 4b1cc9f",
            "independentQa": "PASS at 4b1cc9f",
            "completedNativeRehearsal": "0017 through 0026; prior API and worker guards passed",
        },
        "artifacts": {
            "api": artifact["api"],
            "frontend": artifact["frontend"],
            "frontendZipSha256": "c6eceadce5572ea6190835fd519f060087fc0f8356ed5b50b76d9e3324ff19a3",
            "githubArtifacts": artifact["githubArtifacts"],
        },
        "stacks": stacks,
        "resourceChanges": prep["resourceChanges"],
        "persistentResourceAdditions": 0,
        "sesAlarmNames": [
            v
            for k, v in metadata["stacks"]["Ses"]["resources"].items()
            if ses["Resources"][k]["Type"] == "AWS::CloudWatch::Alarm"
        ],
        "prerequisites": {
            "operatorRoleArn": metadata["operator"]["role"]["Arn"],
            "operatorTrustSha256": sha(
                canonical(metadata["operator"]["role"]["AssumeRolePolicyDocument"])
            ),
            "existingOperatorPolicies": {
                n: sha(canonical(p)) for n, p in metadata["operator"]["inline"].items()
            },
            "operatorInlinePolicyName": "P6Phase4Release",
            "hostedBoundaryArn": boundary["arn"],
            "hostedBoundaryBeforeSha256": sha(canonical(boundary["document"])),
            "hostedReadInlinePolicyName": "P6Phase4TaskDefinitionRead",
            "change": (
                "Only ecs:DescribeTaskDefinition read added to existing CFN role "
                "and boundary; required by task-definition provider update. All o"
                "ther metadata fixes remain deferred."
            ),
            "taskGrant": (
                "Install RunTask/PassRole only after resolving exact new ApiTask "
                "physical ARN from the reviewed stack and verifying its sealed im"
                "age; no family wildcard."
            ),
        },
        "privateTasks": {
            "clusterArn": arn("ecs", "cluster/marathon-photo-dev"),
            "networkConfiguration": metadata["service"]["networkConfiguration"],
            "processingQueueUrl": f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/marathon-photo-dev-processing",
            "bootstrapSecretArn": init_env["MARATHON_BOOTSTRAP_SECRET_ARN"],
            "locatorSecretArn": api_env["MARATHON_LOCATOR_SECRET_ARN"],
            "releaseInventorySha256": source["inventory"],
            "reviewedCoreSha256": source["core"],
            "maximumRuns": 6,
            "maximumSecondsPerRun": 900,
            "additionalOperatorTaskDefinitionRegistrations": 0,
            "owningStackApiRevisionRegistrations": 1,
            "existingInitializerDefinitionChanged": False,
        },
        "pipeline": json.loads((metadata_directory / "pipeline.json").read_bytes()),
        "rollback": {
            "apiTaskArn": metadata["tasks"]["ApiTask"]["taskDefinitionArn"],
            "apiImage": metadata["tasks"]["ApiTask"]["containerDefinitions"][0]["image"],
            "frontendDeploymentId": previous[0]["DeploymentId"],
            "procedure": [
                "Disable sending first",
                "Phase4ActivateApi=false uses retained task revision 3",
                "Update only production alias routing to pinned previous frontend deployment",
                "Restore recorded prior email identity defaults/forwarding",
                "Verify API/web and unchanged pipeline",
                "No SQL downgrade, restore, init, replay or automatic retry",
            ],
        },
        "stages": [
            {
                "id": "prerequisites",
                "scope": (
                    "Resolve private sender; validate seven exact IAM policies in Acc"
                    "ess Analyzer with zero unresolved findings before IAM writes. In"
                    "stall scoped operator inline policy without task-run grant; add "
                    "only required CFN task-definition read to existing identity/boun"
                    "dary. Preserve old policies/trust/denies. Prune at most one olde"
                    "st nondefault boundary version only if five exist."
                ),
            },
            {
                "id": "publish-api",
                "scope": (
                    "Upload sealed original OCI blobs and manifest only to existing i"
                    "mmutable repository/tag; reuse identical digest, reject tag conf"
                    "lict; verify exact digest and bytes."
                ),
            },
            {
                "id": "dormant",
                "scope": (
                    "Six owning-stack UPDATE change sets; only frozen logical IDs, no"
                    " addition/removal/replacement except retained ApiTask revision. "
                    "Sending=false and Phase4ActivateApi=false preserve old service. "
                    "Share private NoEcho proxy using existing encrypted secret. Auth"
                    "orize exact new task revision in the same operator policy after "
                    "revalidation."
                ),
            },
            {
                "id": "migrate",
                "scope": (
                    "Require empty processing queue/quiescent owner window, available"
                    " automated encrypted backup under 24 hours and PITR under 15 min"
                    "utes. Existing private API task with initializer role override r"
                    "uns pinned in-place 0017->0026 core extension; TLS, RLS/catalogu"
                    "e, authority/NOLOGIN/cleanup checks. No initializer replay or pi"
                    "peline toggle."
                ),
            },
            {
                "id": "api",
                "scope": (
                    "Phase4ActivateApi=true; existing service rolls to sealed API. He"
                    "alth and pipeline fingerprints must pass."
                ),
            },
            {
                "id": "frontend",
                "scope": (
                    "Deploy exact sealed prebuilt ZIP through existing app/production"
                    ", never rebuild/create backend. Confirm completion, serving alia"
                    "s and health."
                ),
            },
            {
                "id": "forwarding",
                "scope": (
                    "One private probe first at hops=1, up to five bounded candidates"
                    " only after a clean unsuccessful source measurement. Change the "
                    "bounded existing web parameter and redeploy same ZIP when necess"
                    "ary. Each attempt makes two web server-action requests plus one "
                    "direct API spoof control against absent event UUIDs and nonce .i"
                    "nvalid addresses; no registration or email. Verify known client "
                    "egress HMAC bucket, spoof rejection and synthetic-counter cleanu"
                    "p. Never retry timeout/authority/cleanup failure."
                ),
            },
            {
                "id": "activate",
                "scope": (
                    "After successful forwarding, health, IAM and suppression/monitor"
                    "ing preconditions, set verified email identity default to existi"
                    "ng login configuration, disable identity feedback forwarding to "
                    "email, and set configuration-set SendingEnabled=true through own"
                    "ing SES stack. Sandbox remains; no domain/DNS/access request."
                ),
            },
            {
                "id": "acceptance",
                "scope": (
                    "Attended hosted OTP smoke using one new synthetic registration i"
                    "n an owner-designated existing published synthetic event, regist"
                    "ered through existing authorized staff roster flow. Runtime-only"
                    " verified recipient. One code request (existing sender SDK allow"
                    "s up to three SES submission attempts); no resend. Wrong code re"
                    "fused, correct code authenticates only this event, gallery read,"
                    " replay refused, logout/reuse refused. Then replace synthetic re"
                    "gistration email with .invalid and revoke its live session/chall"
                    "enge via existing roster-email-change path. No photos, biometric"
                    "s or payment calls. Record fixed booleans only."
                ),
            },
            {
                "id": "cleanup-permissions",
                "scope": (
                    "After hosted acceptance, delete only temporary P6Phase4Release o"
                    "perator inline policy. Keep minimum CFN read and application/exe"
                    "cution settings/sending policies needed by deployed runtime."
                ),
            },
        ],
        "cost": {
            "additionalFixedUsdPerMonth": 0,
            "existingSesFixedUsdPerMonth": 2.80,
            "incrementalReleaseSpendCeilingUsd": 1,
            "basis": (
                "Reuse prebuilt artifacts, existing stores/services/roles. At mos"
                "t six 0.25-vCPU/0.5-GiB ARM64 private runs, 15 minutes each, bri"
                "ef API overlap, existing ECR incremental storage, prebuilt Gen3 "
                "upload/optimization and one OTP challenge/up to three provider s"
                "ubmissions. Stop before exceeding these operation counts/deadlin"
                "es; no new budget/monitoring resource."
            ),
        },
        "requiredOwnerDecision": {
            "gate": "production_aws",
            "binding": (
                "Exact final PR head and SHA256 of this operation.json, after ind"
                "ependent delta security review/QA, hosted CI and human merge. In"
                "cludes staged IAM setup/validation, uploads, stack updates, priv"
                "ate database operator, bounded public probes, activation, descri"
                "bed synthetic fixture/test messages/cleanup and rollback. Curren"
                "t conversation authorizes none of these mutations."
            ),
        },
        "excluded": [
            "DNS/domain work",
            "SES production-access submission",
            "new persistent infrastructure",
            "worker/cleanup/queue mapping changes",
            "biometric/provider/payment use",
            "bulk or real participant datasets",
            "formal drift cleanup",
            "non-blocking monitoring/budget improvements",
        ],
        "remainingAcceptance": (
            "P4-006 dedicated-domain authentication and production-access acc"
            "eptance remain outstanding; P6 monitoring acceptance stays defer"
            "red."
        ),
    }
    manifest["iamVerification"] = {}
    for name, updated in [
        ("MarathonPhotoDev-DemoApi", "DemoApiRoleDefaultPolicy5BF8A044"),
        ("MarathonPhotoDev-TaskExecution", "TaskExecutionDefaultPolicy445A8B64"),
    ]:
        role_data = json.loads(
            (ROOT / "infra/.tools/phase4-baseline" / (name + ".private.json")).read_bytes()
        )
        manifest["iamVerification"][name] = {
            "boundaryArn": role_data["boundary"]["arn"],
            "policies": {n: sha(canonical(p)) for n, p in role_data["inline"].items()},
            "updatedPolicyName": updated,
        }
    files = sorted(DIRECTORY.glob("*.py")) + sorted(output.glob("*.json"))
    manifest["filesSha256"] = {
        p.relative_to(ROOT).as_posix(): sha(p.read_bytes())
        for p in files
        if p.name != "operation.json"
    }
    (output / "operation.json").write_bytes(
        json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    )
    return sha((output / "operation.json").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--metadata", type=Path, default=ROOT / "infra/.tools/phase4-launch-bindings"
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=ROOT / "infra/.tools/phase4-artifacts-47919628465/verified.json",
    )
    parser.add_argument("--output", type=Path, default=DIRECTORY / "phase4")
    args = parser.parse_args()
    print(
        json.dumps(
            {"manifestSha256": freeze(args.metadata, args.artifacts, args.output), "awsCalls": 0}
        )
    )
