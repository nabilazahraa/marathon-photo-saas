"""Local AWS CLI metadata-only preflight. No payload reads or AWS mutations."""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOWED = {
    ("sts", "get-caller-identity"),
    ("cloudformation", "describe-type"),
    ("cloudformation", "describe-stacks"),
    ("cloudformation", "list-stack-resources"),
    ("amplifygen3-api", "list-apps"),
    ("amplifygen3-api", "get-app"),
    ("amplifygen3-api", "get-environment"),
    ("amplifygen3-api", "list-plan-violations"),
    ("amplifygen3-api", "list-aliases"),
    ("dynamodb", "describe-table"),
    ("dynamodb", "describe-time-to-live"),
    ("kms", "describe-key"),
    ("kms", "get-key-rotation-status"),
    ("kms", "list-resource-tags"),
    ("secretsmanager", "describe-secret"),
    ("cognito-idp", "describe-user-pool-client"),
    ("apigatewayv2", "get-api"),
    ("s3api", "get-bucket-cors"),
    ("iam", "get-role"),
    ("iam", "list-attached-role-policies"),
}


class AwsFailure(Exception):
    def __init__(self, code, missing=False):
        self.code, self.missing = code, missing


def aws(executable, profile, service, operation, *args):
    if (service, operation) not in ALLOWED:
        raise ValueError("read_only_allowlist_rejected")
    if any(k.startswith("AWS_ENDPOINT_URL") and v for k, v in os.environ.items()):
        raise ValueError("endpoint_override_rejected")
    env = dict(os.environ, AWS_MAX_ATTEMPTS="1", AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off")
    result = subprocess.run(
        [
            executable,
            service,
            operation,
            *args,
            "--profile",
            profile,
            "--region",
            "us-east-1",
            "--output",
            "json",
            "--no-cli-pager",
            "--cli-connect-timeout",
            "5",
            "--cli-read-timeout",
            "15",
        ],
        capture_output=True,
        text=True,
        timeout=45,
        env=env,
    )
    if result.returncode:
        match = re.search(r"An error occurred \(([A-Za-z0-9_.-]+)\)", result.stderr)
        code = match.group(1) if match else "cli_or_session_unavailable"
        missing = code in ("ResourceNotFoundException", "ResourceNotFound", "NoSuchEntity") or (
            service == "cloudformation"
            and operation == "describe-stacks"
            and code == "ValidationError"
            and "does not exist" in result.stderr
        )
        raise AwsFailure(code, missing)
    return json.loads(result.stdout)


def run(b, call, output):
    checks, evidence = {}, {}

    def check(label, fn):
        try:
            checks[label] = fn()
        except AwsFailure as error:
            checks[label] = {"status": "ABSENT" if error.missing else "BLOCKED", "code": error.code}
        except Exception as error:
            checks[label] = {"status": "BLOCKED", "code": type(error).__name__}
        return checks[label]

    def require(value):
        if not value:
            raise ValueError("binding_or_configuration_mismatch")
        return True

    caller = call("sts", "get-caller-identity")
    if caller["Account"] != b["account"]:
        raise ValueError("account_mismatch")
    principal = caller.get("Arn", "")
    if ":assumed-role/" in principal:
        principal = call(
            "iam", "get-role", "--role-name", principal.split(":assumed-role/", 1)[1].split("/")[0]
        )["Role"]["Arn"]
    if re.fullmatch(f"arn:aws:iam::{b['account']}:(role|user)/[A-Za-z0-9+=,.@_/-]+", principal):
        evidence["operator_principal_arn"] = principal
    checks["approved_account"] = True

    def regional():
        response = call(
            "cloudformation",
            "describe-type",
            "--type",
            "RESOURCE",
            "--type-name",
            "AWS::AmplifyGen3::App",
        )
        schema = json.loads(response["Schema"])
        evidence["gen3_schema"] = schema
        evidence["gen3_handler_permissions"] = sorted(
            {p for h in schema.get("handlers", {}).values() for p in h.get("permissions", [])}
        )
        return require(schema.get("typeName") == "AWS::AmplifyGen3::App")

    check("regional_cfn_type", regional)
    check(
        "regional_gen3_api",
        lambda: isinstance(call("amplifygen3-api", "list-apps", "--max-items", "1"), dict),
    )

    # This reports Basic feature/quota violations, NOT the current subscription or usage.
    def basic():
        response = call("amplifygen3-api", "list-plan-violations", "--target-plan", "BASIC")
        evidence["basic_violations"] = response
        return require(isinstance(response.get("Violations"), list) and not response["Violations"])

    check("basic_account_violations", basic)

    def stack():
        state = call(
            "cloudformation", "describe-stacks", "--stack-name", "MarathonPhotoDevHostedWebSessions"
        )["Stacks"][0]
        evidence["session_stack_status"] = state["StackStatus"]
        evidence["session_outputs"] = {
            x["OutputKey"]: x["OutputValue"] for x in state.get("Outputs", [])
        }
        evidence["session_resources"] = call(
            "cloudformation",
            "list-stack-resources",
            "--stack-name",
            "MarathonPhotoDevHostedWebSessions",
        )["StackResourceSummaries"]
        return require(state["StackStatus"] in ("CREATE_COMPLETE", "UPDATE_COMPLETE"))

    check("session_stack", stack)

    def table():
        t = call("dynamodb", "describe-table", "--table-name", "marathon-photo-dev-web-auth")[
            "Table"
        ]
        evidence["session_table_arn"] = t["TableArn"]
        ttl = call("dynamodb", "describe-time-to-live", "--table-name", t["TableName"])[
            "TimeToLiveDescription"
        ]
        return require(
            t["TableArn"]
            == f"arn:aws:dynamodb:us-east-1:{b['account']}:table/marathon-photo-dev-web-auth"
            and t["TableStatus"] == "ACTIVE"
            and t.get("DeletionProtectionEnabled") is True
            and t.get("BillingModeSummary", {}).get("BillingMode") == "PAY_PER_REQUEST"
            and t["KeySchema"] == [{"AttributeName": "pk", "KeyType": "HASH"}]
            and t.get("SSEDescription", {}).get("SSEType") == "KMS"
            and ttl.get("AttributeName") == "ttl"
            and ttl.get("TimeToLiveStatus") == "ENABLED"
        )

    check("session_table", table)
    key_arn = evidence.get("session_outputs", {}).get("SessionKeyArn")
    if key_arn:

        def key():
            k = call("kms", "describe-key", "--key-id", key_arn)["KeyMetadata"]
            tags = {
                t["TagKey"]: t["TagValue"]
                for t in call("kms", "list-resource-tags", "--key-id", key_arn)["Tags"]
            }
            return require(
                k["Arn"] == key_arn
                and k["AWSAccountId"] == b["account"]
                and k["KeyState"] == "Enabled"
                and k["KeyManager"] == "CUSTOMER"
                and k["KeySpec"] == "SYMMETRIC_DEFAULT"
                and all(
                    tags.get(k) == v
                    for k, v in {
                        "project": "marathon-photo",
                        "env": "dev",
                        "component": "web-session",
                    }.items()
                )
                and call("kms", "get-key-rotation-status", "--key-id", key_arn)[
                    "KeyRotationEnabled"
                ]
            )

        check("session_envelope_key", key)
    elif checks.get("session_table") is True:
        checks["session_envelope_key"] = {
            "status": "BLOCKED",
            "code": "existing_table_without_stack_key_binding",
        }

    def secret():
        s = call(
            "secretsmanager",
            "describe-secret",
            "--secret-id",
            "marathon-photo/dev/cognito-web-client",
        )
        evidence["dedicated_secret_arn"] = s["ARN"]
        require(
            re.fullmatch(
                f"arn:aws:secretsmanager:us-east-1:{b['account']}:secret:marathon-photo/dev/cognito-web-client-[A-Za-z0-9]{{6}}",
                s["ARN"],
            )
        )
        if s.get("KmsKeyId"):
            require(
                call("kms", "describe-key", "--key-id", s["KmsKeyId"])["KeyMetadata"]["KeyManager"]
                == "AWS"
            )
        return require(
            not s.get("DeletedDate")
            and any("AWSCURRENT" in v for v in s.get("VersionIdsToStages", {}).values())
        )

    check("dedicated_secret_metadata", secret)

    def cognito():
        # CLI projection excludes ClientSecret before subprocess output is captured.
        c = call(
            "cognito-idp",
            "describe-user-pool-client",
            "--user-pool-id",
            b["cognitoPoolId"],
            "--client-id",
            b["cognitoClientId"],
            "--query",
            "UserPoolClient.{ClientId:ClientId,UserPoolId:UserPoolId,CallbackURLs:CallbackURLs,LogoutURLs:LogoutURLs,AllowedOAuthFlows:AllowedOAuthFlows,AllowedOAuthScopes:AllowedOAuthScopes}",
        )
        evidence["cognito_urls"] = {
            "callbacks": c.get("CallbackURLs", []),
            "logout": c.get("LogoutURLs", []),
        }
        return require(
            c["ClientId"] == b["cognitoClientId"]
            and c["UserPoolId"] == b["cognitoPoolId"]
            and "code" in c.get("AllowedOAuthFlows", [])
            and "openid" in c.get("AllowedOAuthScopes", [])
            and "http://localhost:3000/auth/callback" in c.get("CallbackURLs", [])
            and "http://localhost:3000/login" in c.get("LogoutURLs", [])
        )

    check("existing_cognito_binding", cognito)

    def api():
        a = call("apigatewayv2", "get-api", "--api-id", b["apiId"])
        evidence["api_cors"] = a.get("CorsConfiguration", {})
        return require(
            a["ApiEndpoint"] == b["apiOrigin"]
            and "http://localhost:3000" in a.get("CorsConfiguration", {}).get("AllowOrigins", [])
        )

    check("existing_api_binding", api)
    check(
        "originals_cors",
        lambda: bool(
            evidence.setdefault(
                "originals_cors",
                call(
                    "s3api",
                    "get-bucket-cors",
                    "--bucket",
                    b["originalsBucket"],
                    "--expected-bucket-owner",
                    b["account"],
                ),
            ).get("CORSRules")
        ),
    )

    def app():
        a = call("amplifygen3-api", "get-app", "--app-name", b["appName"])
        require(
            a["AppArn"] == f"arn:aws:amplifygen3:us-east-1:{b['account']}:app/{b['appName']}"
            and not a.get("Backend")
            and not a.get("SourceConfig")
        )
        e = call(
            "amplifygen3-api",
            "get-environment",
            "--app-name",
            b["appName"],
            "--environment-name",
            "production",
        )
        evidence["production_environment"] = {
            k: e[k]
            for k in (
                "EnvironmentArn",
                "EnvironmentRoleArn",
                "EnvironmentRolePermissionMode",
                "Web",
                "NetworkConfig",
            )
            if k in e
        }
        evidence["production_aliases"] = call(
            "amplifygen3-api",
            "list-aliases",
            "--app-name",
            b["appName"],
            "--environment-name",
            "production",
        ).get("Aliases", [])
        role = call("iam", "get-role", "--role-name", "MarathonPhotoDev-Gen3Web")["Role"]
        require(
            role["Arn"] == e["EnvironmentRoleArn"] and e["EnvironmentRolePermissionMode"] == "FULL"
        )
        require(
            role.get("PermissionsBoundary", {}).get("PermissionsBoundaryArn")
            == f"arn:aws:iam::{b['account']}:policy/marathon-photo/dev/Gen3WebBoundary"
        )
        attached = call(
            "iam", "list-attached-role-policies", "--role-name", "MarathonPhotoDev-Gen3Web"
        )["AttachedPolicies"]
        return require(not attached and not e.get("NetworkConfig"))

    check("existing_gen3_app", app)
    checks["current_basic_plan_and_headroom"] = {
        "status": "MANUAL_READ_ONLY_REQUIRED",
        "code": "console_manage_plan_and_usage",
    }
    checks["secret_payload_client_binding"] = {"status": "NOT_READ", "code": "metadata_only"}
    (output / "checks.json").write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")
    (output / "bindings-evidence.private.json").write_text(
        json.dumps(evidence, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps(checks))
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--aws-exe", required=True)
    parser.add_argument("--profile", default="marathon-dev")
    parser.add_argument(
        "--bindings",
        type=Path,
        default=ROOT / ".storage/stage2-gen3-20261205/bindings.private.json",
    )
    args = parser.parse_args()
    output = (
        ROOT
        / ".storage/stage2-gen3-20261205"
        / dt.datetime.now(dt.UTC).strftime("preflight-%Y%m%dT%H%M%S%fZ")
    )
    output.mkdir(parents=True)
    try:
        b = json.loads(args.bindings.read_text(encoding="utf-8-sig"))
        if b["region"] != "us-east-1" or b["appName"] != "marathon-photo-dev-web":
            raise ValueError("target_mismatch")
        run(b, lambda *a: aws(args.aws_exe, args.profile, *a), output)
    except Exception as error:
        result = {
            "preflight_blocked": True,
            "code": error.code if isinstance(error, AwsFailure) else type(error).__name__,
        }
        (output / "checks.json").write_text(json.dumps(result) + "\n")
        print(json.dumps(result))
        return 1
    print("read_only_preflight_finished_review_checks_not_deployment_approval")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
