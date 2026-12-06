"""One explicit, hash-approved deployment stage per invocation. Never run automatically."""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

from manifest import RELEASE, ROOT, safe, verify

STAGES = (
    "install-iam",
    "prepare-web",
    "create-web-change-set",
    "execute-change-set",
    "prepare-urls-cors",
    "apply-cognito",
    "create-cors-change-set",
    "deploy-frontend",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=STAGES, required=True)
    parser.add_argument("--aws-exe", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--approved-manifest-sha256", required=True)
    parser.add_argument("--approve-stage", action="store_true")
    parser.add_argument("--change-set-arn")
    parser.add_argument("--kind", choices=("api", "s3"))
    args = parser.parse_args()
    if not args.approve_stage:
        raise ValueError("explicit_stage_approval_required")
    source = verify(RELEASE / "release-manifest.json", args.approved_manifest_sha256)
    manifest_names = {e["path"] for e in source["files"]}
    b = json.loads((RELEASE / "bindings.private.json").read_bytes())
    if (
        b["region"] != "us-east-1"
        or b["appName"] != "marathon-photo-dev-web"
        or not re.fullmatch("[0-9]{12}", b["account"])
    ):
        raise ValueError("target_mismatch")
    if any(k.startswith("AWS_ENDPOINT_URL") and v for k, v in os.environ.items()):
        raise ValueError("endpoint_override_rejected")
    prepared = RELEASE / "prepared"
    prepared.mkdir(exist_ok=True)

    def save(name, value):
        (prepared / name).write_bytes((json.dumps(value, indent=2) + "\n").encode())

    def cli(service, operation, *parts, cwd=ROOT):
        result = subprocess.run(
            [
                args.aws_exe,
                service,
                operation,
                *map(str, parts),
                "--profile",
                args.profile,
                "--region",
                "us-east-1",
                "--output",
                "json",
                "--no-cli-pager",
                "--cli-connect-timeout",
                "5",
                "--cli-read-timeout",
                "60",
            ],
            capture_output=True,
            text=True,
            cwd=cwd,
            env=dict(os.environ, AWS_MAX_ATTEMPTS="1", AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off"),
        )
        if result.returncode:
            match = re.search(r"An error occurred \(([A-Za-z0-9_.-]+)\)", result.stderr)
            raise RuntimeError(
                "aws_stage_failed_" + (match.group(1) if match else "cli_or_session_unavailable")
            )
        data = json.loads(result.stdout) if result.stdout.strip() else {}
        if (
            not operation.startswith(("get-", "describe-", "list-"))
            and "--generate-cli-skeleton" not in parts
        ):
            with (RELEASE / "stage-audit.jsonl").open("a", encoding="utf-8") as audit:
                audit.write(
                    json.dumps(
                        {
                            "utc": dt.datetime.now(dt.UTC).isoformat(),
                            "stage": args.stage,
                            "operation": service + ":" + operation,
                            "manifest_sha256": args.approved_manifest_sha256,
                            "result_id": (
                                data.get("Id") or data.get("StackId")
                                if isinstance(data, dict)
                                else None
                            ),
                            "success": True,
                        }
                    )
                    + "\n"
                )
        return data

    caller = cli("sts", "get-caller-identity")
    if caller["Account"] != b["account"]:
        raise ValueError("account_mismatch")
    if args.stage in ("create-web-change-set", "deploy-frontend"):
        if (
            b.get("basicPlanConfirmed") is not True
            or b.get("basicUsageHeadroomConfirmed") is not True
        ):
            raise ValueError("read_only_basic_plan_and_usage_confirmation_required")
    iam_prefix = f"arn:aws:iam::{b['account']}:"
    policy_prefix = iam_prefix + "policy/marathon-photo/dev/"
    execution = iam_prefix + "role/marathon-photo/dev/MarathonPhotoDev-Gen3Execution"
    if args.stage in ("create-web-change-set", "deploy-frontend"):
        if not caller["Arn"].startswith(
            f"arn:aws:sts::{b['account']}:assumed-role/MarathonPhotoDev-Gen3Deploy/"
        ):
            raise ValueError("bounded_gen3_deploy_role_required")

    def file(name):
        path = prepared / name
        return sealed(path)

    def sealed(path):
        safe(path)
        rel = path.relative_to(ROOT).as_posix()
        if rel not in manifest_names:
            raise ValueError("reseal_and_approve_prepared_inputs_first")
        return "file://" + str(path)

    if args.stage == "install-iam":
        principal = b.get("operatorPrincipalArn", "")
        if not re.fullmatch(re.escape(iam_prefix) + r"(role|user)/[A-Za-z0-9+=,.@_/-]+", principal):
            raise ValueError("verified_operator_principal_binding_required")
        # Initial installation only. An existing name/partial attempt fails rather
        # than overwriting a policy version or repeating a grant.
        policies = RELEASE / "policies"
        for name in (
            "Gen3WebBoundary",
            "Gen3PreviewBoundary",
            "Gen3ExecutionBoundary",
            "Gen3DeployBoundary",
            "Gen3ExecutionTrust",
            "Gen3DeployTrust",
            "Gen3ExecutionPermissions",
            "Gen3Operator",
        ):
            path = policies / (name + ".json")
            if not path.is_file() or path.relative_to(ROOT).as_posix() not in manifest_names:
                raise ValueError("sealed_exact_policy_and_trust_required")
        if (
            json.loads((policies / "Gen3DeployTrust.json").read_bytes())["Statement"][0][
                "Principal"
            ]["AWS"]
            != principal
        ):
            raise ValueError("operator_trust_binding_mismatch")
        for operation, key, names in (
            (
                "get-policy",
                "--policy-arn",
                [
                    policy_prefix + n
                    for n in (
                        "Gen3WebBoundary",
                        "Gen3PreviewBoundary",
                        "Gen3ExecutionBoundary",
                        "Gen3DeployBoundary",
                    )
                ],
            ),
            (
                "get-role",
                "--role-name",
                ["MarathonPhotoDev-Gen3Execution", "MarathonPhotoDev-Gen3Deploy"],
            ),
        ):
            for name in names:
                try:
                    cli("iam", operation, key, name)
                except RuntimeError as error:
                    if str(error) != "aws_stage_failed_NoSuchEntity":
                        raise
                else:
                    raise ValueError("existing_iam_resource_inspect_without_retry")
        for name in (
            "Gen3WebBoundary",
            "Gen3PreviewBoundary",
            "Gen3ExecutionBoundary",
            "Gen3DeployBoundary",
        ):
            cli(
                "iam",
                "create-policy",
                "--policy-name",
                name,
                "--path",
                "/marathon-photo/dev/",
                "--policy-document",
                "file://" + str(policies / (name + ".json")),
            )
        for suffix, document in (
            ("Gen3Execution", "Gen3ExecutionPermissions"),
            ("Gen3Deploy", "Gen3Operator"),
        ):
            trust = policies / (suffix + "Trust.json")
            if not trust.is_file():
                raise ValueError("sealed_exact_trust_required")
            cli(
                "iam",
                "create-role",
                "--role-name",
                "MarathonPhotoDev-" + suffix,
                "--path",
                "/marathon-photo/dev/",
                "--permissions-boundary",
                policy_prefix + suffix + "Boundary",
                "--assume-role-policy-document",
                "file://" + str(trust),
            )
            cli(
                "iam",
                "put-role-policy",
                "--role-name",
                "MarathonPhotoDev-" + suffix,
                "--policy-name",
                "FrontendOnly",
                "--policy-document",
                "file://" + str(policies / (document + ".json")),
            )
    elif args.stage == "prepare-web":
        if not re.fullmatch(
            f"arn:aws:secretsmanager:us-east-1:{b['account']}:secret:marathon-photo/dev/cognito-web-client-[A-Za-z0-9]{{6}}",
            b["secretArn"],
        ):
            raise ValueError("exact_dedicated_secret_required")
        origin = b.get("hostedOrigin", "")
        if origin and not re.fullmatch(r"https://[a-z0-9][a-z0-9-]{0,62}\.amplify\.app", origin):
            raise ValueError("exact_hosted_origin_required")
        params = dict(
            ApprovedDevAccount=b["account"],
            HostedOrigin=origin,
            ApiOrigin=b["apiOrigin"],
            CognitoIssuer=b["cognitoIssuer"],
            CognitoClientId=b["cognitoClientId"],
            CognitoDomain=b["cognitoDomain"],
            CognitoClientSecretArn=b["secretArn"],
        )
        save(
            "web-parameters.json",
            [{"ParameterKey": k, "ParameterValue": v} for k, v in params.items()],
        )
    elif args.stage == "create-web-change-set":
        template = RELEASE / "cdk.out/MarathonPhotoDevHostedWebSessions.template.json"
        sealed(template)
        if "LOCAL_ONLY" in template.read_text():
            raise ValueError("exact_head_owner_source_release_still_required")
        file("web-parameters.json")
        # CREATE vs UPDATE is supplied only by the independently inspected preflight
        # binding, never guessed from a failed describe call.
        mode = b.get("webChangeSetType")
        if mode not in ("CREATE", "UPDATE"):
            raise ValueError("verified_stack_create_or_update_binding_required")
        data = cli(
            "cloudformation",
            "create-change-set",
            "--stack-name",
            "MarathonPhotoDevHostedWebSessions",
            "--change-set-name",
            "marathon-photo-gen3-web-" + dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S"),
            "--change-set-type",
            mode,
            "--role-arn",
            execution,
            "--capabilities",
            "CAPABILITY_NAMED_IAM",
            "--template-body",
            "file://" + str(template),
            "--parameters",
            file("web-parameters.json"),
        )
        save(
            "web-change-set-receipt.json",
            {"Id": data["Id"], "StackId": data["StackId"], "RoleArn": execution},
        )
    elif args.stage == "execute-change-set":
        arn = args.change_set_arn or ""
        if not re.fullmatch(
            f"arn:aws:cloudformation:us-east-1:{b['account']}:changeSet/marathon-photo-gen3-[A-Za-z0-9-]+/[A-Za-z0-9-]+",
            arn,
        ):
            raise ValueError("exact_approved_change_set_arn_required")
        change = cli("cloudformation", "describe-change-set", "--change-set-name", arn)
        stack_name = change["StackName"]
        if change["Status"] != "CREATE_COMPLETE" or change["ExecutionStatus"] != "AVAILABLE":
            raise ValueError("change_set_not_available")
        expected_stack = {
            "api": "MarathonPhotoDevHostedRuntime",
            "s3": "MarathonPhotoDevStorage",
        }.get(args.kind, "MarathonPhotoDevHostedWebSessions")
        if stack_name != expected_stack:
            raise ValueError("change_set_stack_binding_mismatch")
        if args.kind:
            changes = change.get("Changes", [])
            if (
                len(changes) != 1
                or changes[0]["ResourceChange"]["LogicalResourceId"]
                != ("HttpApi" if args.kind == "api" else "Originals63BA965B")
                or changes[0]["ResourceChange"].get("Replacement") != "False"
            ):
                raise ValueError("cors_resource_diff_not_exact")
        else:
            file("web-change-set-receipt.json")
            receipt = json.loads((prepared / "web-change-set-receipt.json").read_bytes())
            if (
                receipt["Id"] != arn
                or receipt["RoleArn"] != execution
                or receipt["StackId"] != change["StackId"]
            ):
                raise ValueError("execution_role_binding_mismatch")
        candidate = (
            prepared / (args.kind + "-cors.json")
            if args.kind
            else RELEASE / "cdk.out/MarathonPhotoDevHostedWebSessions.template.json"
        )
        sealed(candidate)
        actual = cli(
            "cloudformation",
            "get-template",
            "--change-set-name",
            arn,
            "--template-stage",
            "Original",
        )["TemplateBody"]
        if isinstance(actual, str):
            actual = json.loads(actual)
        if actual != json.loads(candidate.read_bytes()):
            raise ValueError("change_set_template_differs_from_approved_source")
        # Approval names this exact immutable change-set ARN; preparation never executes it.
        cli("cloudformation", "execute-change-set", "--change-set-name", arn)
    elif args.stage == "prepare-urls-cors":
        origin = b.get("hostedOrigin", "")
        if not re.fullmatch(r"https://[a-z0-9][a-z0-9-]{0,62}\.amplify\.app", origin):
            raise ValueError("exact_hosted_origin_required")
        shape = cli("cognito-idp", "update-user-pool-client", "--generate-cli-skeleton", "input")
        names = list(shape)
        if not all(re.fullmatch("[A-Za-z0-9]+", k) for k in names):
            raise ValueError("unexpected_client_schema")
        projection = "UserPoolClient.{" + ",".join(k + ":" + k for k in names) + "}"
        current = cli(
            "cognito-idp",
            "describe-user-pool-client",
            "--user-pool-id",
            b["cognitoPoolId"],
            "--client-id",
            b["cognitoClientId"],
            "--query",
            projection,
        )
        current = {k: v for k, v in current.items() if v is not None}
        if (
            current.get("ClientId") != b["cognitoClientId"]
            or current.get("UserPoolId") != b["cognitoPoolId"]
        ):
            raise ValueError("cognito_binding_mismatch")
        save("cognito-before.json", current)
        for key, suffix in (("CallbackURLs", "/auth/callback"), ("LogoutURLs", "/login")):
            if "http://localhost:3000" + suffix not in current.get(key, []):
                raise ValueError("localhost_url_missing")
            current[key] = sorted(set(current[key] + [origin + suffix]))
        save("cognito-update.json", current)
        for kind, stack, logical in (
            ("api", "MarathonPhotoDevHostedRuntime", "HttpApi"),
            ("s3", "MarathonPhotoDevStorage", "Originals63BA965B"),
        ):
            t = cli(
                "cloudformation",
                "get-template",
                "--stack-name",
                stack,
                "--template-stage",
                "Original",
            )["TemplateBody"]
            if isinstance(t, str):
                t = json.loads(t)
            save(kind + "-before.json", t)
            props = t["Resources"][logical]["Properties"]
            field = (
                props["CorsConfiguration"]["AllowOrigins"]
                if kind == "api"
                else props["CorsConfiguration"]["Fn::If"][1]["CorsRules"][0]["AllowedOrigins"]
            )
            if field != [{"Ref": "DashboardOrigin" if kind == "api" else "UploadOrigin"}]:
                raise ValueError("unexpected_live_cors")
            field.append(origin)
            save(kind + "-cors.json", t)
            state = cli("cloudformation", "describe-stacks", "--stack-name", stack)["Stacks"][0]
            parameters = state["Parameters"]
            expected_parameter = "DashboardOrigin" if kind == "api" else "UploadOrigin"
            if (
                next(
                    p["ParameterValue"]
                    for p in parameters
                    if p["ParameterKey"] == expected_parameter
                )
                != "http://localhost:3000"
            ):
                raise ValueError("localhost_origin_changed")
            save(
                kind + "-parameters.json",
                [{"ParameterKey": p["ParameterKey"], "UsePreviousValue": True} for p in parameters],
            )
    elif args.stage == "apply-cognito":
        before = json.loads((prepared / "cognito-before.json").read_bytes())
        file("cognito-before.json")
        names = list(
            cli("cognito-idp", "update-user-pool-client", "--generate-cli-skeleton", "input")
        )
        if not all(re.fullmatch("[A-Za-z0-9]+", k) for k in names):
            raise ValueError("unexpected_client_schema")
        projection = "UserPoolClient.{" + ",".join(k + ":" + k for k in names) + "}"
        current = cli(
            "cognito-idp",
            "describe-user-pool-client",
            "--user-pool-id",
            b["cognitoPoolId"],
            "--client-id",
            b["cognitoClientId"],
            "--query",
            projection,
        )
        if {k: v for k, v in current.items() if v is not None} != before:
            raise ValueError("cognito_changed_since_preparation_reprepare_without_update")
        cli(
            "cognito-idp",
            "update-user-pool-client",
            "--cli-input-json",
            file("cognito-update.json"),
            "--query",
            "UserPoolClient.ClientId",
        )
    elif args.stage == "create-cors-change-set":
        if not args.kind:
            raise ValueError("one_cors_stack_kind_required")
        stack = "MarathonPhotoDevHostedRuntime" if args.kind == "api" else "MarathonPhotoDevStorage"
        file(args.kind + "-before.json")
        actual = cli(
            "cloudformation", "get-template", "--stack-name", stack, "--template-stage", "Original"
        )["TemplateBody"]
        if isinstance(actual, str):
            actual = json.loads(actual)
        if actual != json.loads((prepared / (args.kind + "-before.json")).read_bytes()):
            raise ValueError("live_template_changed_reprepare_without_change_set")
        data = cli(
            "cloudformation",
            "create-change-set",
            "--stack-name",
            stack,
            "--change-set-name",
            "marathon-photo-gen3-cors-"
            + args.kind
            + "-"
            + dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S"),
            "--change-set-type",
            "UPDATE",
            "--template-body",
            file(args.kind + "-cors.json"),
            "--parameters",
            file(args.kind + "-parameters.json"),
            "--capabilities",
            "CAPABILITY_NAMED_IAM",
        )
        save(args.kind + "-change-set-receipt.json", {"Id": data["Id"], "StackId": data["StackId"]})
    elif args.stage == "deploy-frontend":
        app = cli("amplifygen3-api", "get-app", "--app-name", b["appName"])
        if (
            app["AppArn"] != f"arn:aws:amplifygen3:us-east-1:{b['account']}:app/{b['appName']}"
            or app.get("Backend")
            or app.get("SourceConfig")
            or app.get("WafConfigs")
        ):
            raise ValueError("frontend_only_app_binding_failed")
        e = cli(
            "amplifygen3-api",
            "get-environment",
            "--app-name",
            b["appName"],
            "--environment-name",
            "production",
        )
        expected_role = iam_prefix + "role/marathon-photo/dev/MarathonPhotoDev-Gen3Web"
        if (
            e["EnvironmentRoleArn"] != expected_role
            or e["EnvironmentRolePermissionMode"] != "FULL"
            or e.get("NetworkConfig")
        ):
            raise ValueError("environment_role_binding_failed")
        log_configs = [e.get("Web", {}).get("AccessLogConfig", {})] + e.get("WafLogConfigs", [])
        if len(log_configs) != 2 or any(
            c.get(destination, {}).get("Status") != "DISABLED"
            or c.get(destination, {}).get("SamplingRate", 0) != 0
            for c in log_configs
            for destination in ("CloudWatchLogsConfig", "S3Config")
        ):
            raise ValueError("request_log_delivery_not_confirmed_disabled")
        env = {
            v["Key"]: v.get("Value")
            for v in cli(
                "amplifygen3-api",
                "list-environment-variables",
                "--app-name",
                b["appName"],
                "--environment-name",
                "production",
            )["EnvironmentVariables"]
        }
        outputs = {
            x["OutputKey"]: x["OutputValue"]
            for x in cli(
                "cloudformation",
                "describe-stacks",
                "--stack-name",
                "MarathonPhotoDevHostedWebSessions",
            )["Stacks"][0]["Outputs"]
        }
        expected_env = {
            "MARATHON_ENVIRONMENT": "development",
            "MARATHON_WEB_SESSION_STORE": "dynamodb",
            "MARATHON_WEB_SESSION_TABLE": "marathon-photo-dev-web-auth",
            "MARATHON_WEB_SESSION_KEY_ARN": outputs["SessionKeyArn"],
            "MARATHON_WEB_ORIGIN": b["hostedOrigin"],
            "MARATHON_API_BASE_URL": b["apiOrigin"],
            "MARATHON_COGNITO_ISSUER": b["cognitoIssuer"],
            "MARATHON_COGNITO_CLIENT_ID": b["cognitoClientId"],
            "MARATHON_COGNITO_DOMAIN": b["cognitoDomain"],
            "MARATHON_COGNITO_CLIENT_SECRET_ARN": b["secretArn"],
        }
        if (
            any(env.get(k) != v for k, v in expected_env.items())
            or "MARATHON_COGNITO_CLIENT_SECRET" in env
        ):
            raise ValueError("runtime_configuration_not_bound")
        aliases = cli(
            "amplifygen3-api",
            "list-aliases",
            "--app-name",
            b["appName"],
            "--environment-name",
            "production",
        )["Aliases"]
        if not b.get("hostedOrigin") or not any(
            a.get("Type") == "ENVIRONMENT" and a.get("Url", "").rstrip("/") == b["hostedOrigin"]
            for a in aliases
        ):
            raise ValueError("actual_production_url_not_bound")
        role = cli("iam", "get-role", "--role-name", "MarathonPhotoDev-Gen3Web")["Role"]
        if (
            role["Arn"] != expected_role
            or role.get("PermissionsBoundary", {}).get("PermissionsBoundaryArn")
            != policy_prefix + "Gen3WebBoundary"
        ):
            raise ValueError("runtime_boundary_binding_failed")
        if cli("iam", "list-attached-role-policies", "--role-name", "MarathonPhotoDev-Gen3Web")[
            "AttachedPolicies"
        ]:
            raise ValueError("unexpected_attached_runtime_policy")
        # A bounded Gen3Deploy role explicitly denies app/default-role creation.
        cli(
            "amplifygen3",
            "deploy",
            "--app",
            b["appName"],
            "--env",
            "production",
            "--config",
            "amplify.jsonc",
            cwd=RELEASE / "candidate-web-source",
        )
    print(
        json.dumps(
            {"stage_completed": args.stage, "manifest_sha256": args.approved_manifest_sha256}
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Exception class and our fixed diagnostic label only; no provider payload.
        label = (
            str(error)
            if isinstance(error, (ValueError, RuntimeError))
            and re.fullmatch("[a-zA-Z0-9_]+", str(error))
            else type(error).__name__
        )
        print(json.dumps({"stage_blocked": True, "label": label}))
        sys.exit(1)
