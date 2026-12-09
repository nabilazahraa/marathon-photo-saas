"""Finite prerequisites diagnostics; never serialize exception messages or inputs."""

import ast
import re
import subprocess
import urllib.error
from contextlib import contextmanager
from functools import lru_cache, wraps

from phase4_contract import OperationFailure

STAGES = {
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
    "recovery",
    "offline",
}
ACTIVE_STAGE = "offline"
SINK = None
RECEIPT_SINK = None

METHODS = {
    "cloudtrail": {"lookup_events"},
    "iam": {
        "get_role",
        "list_role_policies",
        "list_attached_role_policies",
        "get_role_policy",
        "get_policy",
        "get_policy_version",
        "list_policy_versions",
        "delete_policy_version",
        "create_policy_version",
        "put_role_policy",
        "update_assume_role_policy",
    },
    "lambda": {"get_function_configuration", "list_event_source_mappings"},
    "cloudformation": {"list_exports"},
    "accessanalyzer": {"validate_policy"},
    "secretsmanager": {"get_secret_value"},
}
LABELS = {f"{service}.{method}" for service, methods in METHODS.items() for method in methods} | {
    "prerequisites.session",
    "prerequisites.pipeline",
    "prerequisites.install",
    "prerequisites.journal",
}
METHODS.update(
    {
        "ecr": {
            "describe_repositories",
            "batch_get_image",
            "batch_check_layer_availability",
            "initiate_layer_upload",
            "upload_layer_part",
            "complete_layer_upload",
            "put_image",
        },
        "ecs": {
            "describe_task_definition",
            "describe_services",
            "run_task",
            "describe_tasks",
            "stop_task",
        },
        "rds": {"describe_db_instances", "describe_db_snapshots"},
        "sqs": {"get_queue_attributes"},
        "logs": {"get_log_events"},
        "sts": {"get_caller_identity", "assume_role"},
        "cloudwatch": {"describe_alarms"},
        "sesv2": {
            "get_configuration_set",
            "get_account",
            "get_email_identity",
            "put_email_identity_configuration_set_attributes",
            "put_email_identity_feedback_attributes",
        },
    }
)
METHODS["iam"].add("delete_role_policy")
METHODS["cloudformation"].update(
    {
        "describe_stacks",
        "get_template",
        "create_change_set",
        "describe_change_set",
        "execute_change_set",
        "delete_change_set",
        "list_stack_resources",
    }
)
LABELS.update(f"{service}.{method}" for service, methods in METHODS.items() for method in methods)
LABELS.update({f"stage.{stage}" for stage in STAGES})
LABELS.update(
    {
        "artifact.publish",
        "amplify.publish",
        "cloudformation.update",
        "http.health",
        "http.otp",
        "credentials.export",
        "credentials.assume",
        "private.transport",
        "private.database",
        "private.migrate",
        "private.forwarding",
    }
)
LABELS.update(
    "amplify." + action
    for action in {
        "get-app",
        "get-deployment",
        "get-environment",
        "list-aliases",
        "list-deployments-for-environment",
        "update-alias-routing",
    }
)
CODES = {
    "AccessDenied",
    "AccessDeniedException",
    "ExpiredToken",
    "ExpiredTokenException",
    "InvalidClientTokenId",
    "UnrecognizedClientException",
    "Throttling",
    "ThrottlingException",
    "TooManyRequestsException",
    "LimitExceeded",
    "LimitExceededException",
    "MalformedPolicyDocument",
    "InvalidInput",
    "NoSuchEntity",
    "ServiceFailure",
    "ServiceUnavailable",
    "RequestLimitExceeded",
}
LOCAL_CODES = {
    "ParamValidationError",
    "EndpointConnectionError",
    "ConnectTimeoutError",
    "ReadTimeoutError",
    "SSLError",
    "ConnectionClosedError",
    "NoCredentialsError",
    "PartialCredentialsError",
    "CredentialRetrievalError",
    "TokenRetrievalError",
}
CODES.update(
    {
        "InvalidLayerPartException",
        "LayerPartTooSmallException",
        "UploadNotFoundException",
        "LayerAlreadyExistsException",
        "ImageAlreadyExistsException",
        "ImageTagAlreadyExistsException",
        "LayersNotFoundException",
        "InvalidLayerException",
        "InvalidParameterException",
        "ServerException",
        "KmsException",
        "RepositoryNotFoundException",
        "ResourceNotFoundException",
        "ValidationError",
        "NotFoundException",
        "BadRequestException",
        "ConflictException",
        "MessageRejected",
        "AccountSuspendedException",
        "SendingPausedException",
    }
)


@lru_cache(maxsize=1)
def guards():
    from phase4_contract import DIRECTORY

    result = set()
    for path in DIRECTORY.glob("phase4*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                index = (
                    1 if node.func.id == "require" else 0 if node.func.id == "ValueError" else None
                )
                if index is not None and len(node.args) > index:
                    value = node.args[index]
                    if (
                        isinstance(value, ast.Constant)
                        and isinstance(value.value, str)
                        and re.fullmatch(r"[a-z0-9_]{1,100}", value.value)
                    ):
                        result.add(value.value)
    return result


def set_stage(stage):
    global ACTIVE_STAGE, SINK, RECEIPT_SINK
    ACTIVE_STAGE = stage if stage in STAGES else "offline"
    SINK = None
    RECEIPT_SINK = None


def bind_failure_sink(sink):
    global SINK
    SINK = sink


def bind_receipt_sink(sink):
    global RECEIPT_SINK
    RECEIPT_SINK = sink


def receipt(values):
    if RECEIPT_SINK:
        RECEIPT_SINK(values)


def check_cli(process, label):
    if process.returncode:
        raw = process.stderr or b""
        text = raw.decode(errors="replace") if isinstance(raw, bytes) else raw
        match = re.search(r"An error occurred \(([A-Za-z][A-Za-z0-9]+)\)", text)
        code = match[1] if match and match[1] in CODES else "CliExitError"
        raise OperationFailure(label, code)


def failure_report(error):
    failure = (
        error
        if isinstance(error, OperationFailure)
        else DiagnosticFailure(getattr(error, "_phase4_operation", "stage." + ACTIVE_STAGE), error)
    )
    report = failure.report()
    if SINK:
        try:
            SINK(report)
        except Exception:
            pass
    return report


def diagnosed(label):
    def decorate(function):
        @wraps(function)
        def run(*args, **kwargs):
            with operation(label):
                return function(*args, **kwargs)

        return run

    return decorate


def error_code(error):
    from botocore import exceptions

    if isinstance(error, exceptions.ClientError):
        code = error.response.get("Error", {}).get("Code")
        return code if isinstance(code, str) and code in CODES else "UnrecognizedAwsError"
    if isinstance(error, subprocess.TimeoutExpired):
        return "ProcessTimeout"
    if isinstance(error, urllib.error.HTTPError):
        return (
            "Http" + str(error.code)
            if type(error.code) is int and 100 <= error.code <= 599
            else "HttpError"
        )
    if isinstance(error, urllib.error.URLError):
        return "HttpTransportError"
    for code in sorted(LOCAL_CODES):
        if isinstance(error, getattr(exceptions, code)):
            return code
    for kind, code in [
        (KeyError, "LocalKeyError"),
        (TypeError, "LocalTypeError"),
        (ValueError, "LocalValueError"),
        (OSError, "LocalIoError"),
    ]:
        if isinstance(error, kind):
            return code
    return "UnrecognizedLocalError"


class DiagnosticFailure(OperationFailure):
    def __init__(self, label, error):
        super().__init__(label if label in LABELS else "prerequisites.install", error_code(error))
        self.guard = (
            str(error) if isinstance(error, ValueError) and str(error) in guards() else None
        )

    def report(self):
        return {**super().report(), **({"guard": self.guard} if self.guard else {})}


@contextmanager
def operation(label):
    if label not in LABELS:
        raise ValueError("unreviewed_diagnostic_operation")
    try:
        yield
    except OperationFailure:
        raise
    except ValueError as error:
        if re.fullmatch(r"[a-z0-9_]+", str(error)):
            if not hasattr(error, "_phase4_operation"):
                error._phase4_operation = label
            raise  # Preserve existing fixed guard labels.
        raise DiagnosticFailure(label, error) from None
    except Exception as error:
        raise DiagnosticFailure(label, error) from None


class DiagnosticClient:
    def __init__(self, client, service):
        self.client = client
        self.service = service

    def __getattr__(self, method):
        if method == "get_paginator":

            def paginator(name):
                if name not in METHODS[self.service]:
                    raise ValueError("unreviewed_diagnostic_operation")
                client = self.client

                class Pages:
                    def paginate(self, **kwargs):
                        with operation(self_service + "." + name):
                            yield from client.get_paginator(name).paginate(**kwargs)

                self_service = self.service
                return Pages()

            return paginator
        if method not in METHODS[self.service]:
            raise ValueError("unreviewed_diagnostic_operation")

        def invoke(**kwargs):
            with operation(self.service + "." + method):
                return getattr(self.client, method)(**kwargs)

        return invoke


class DiagnosticSession:
    def __init__(self, session):
        self.session = session

    def get_credentials(self):
        return self.session.get_credentials()

    def client(self, service, **kwargs):
        if service not in METHODS:
            raise ValueError("unreviewed_diagnostic_service")
        # Client construction (credentials, models, TLS setup) can itself fail.
        with operation("prerequisites.session"):
            if service == "ecr" and "config" in kwargs:
                from botocore.config import Config

                kwargs["config"] = kwargs["config"].merge(
                    Config(connect_timeout=10, read_timeout=300, retries={"total_max_attempts": 1})
                )
            return DiagnosticClient(self.session.client(service, **kwargs), service)
