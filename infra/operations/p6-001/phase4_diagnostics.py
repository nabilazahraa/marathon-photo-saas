"""Finite prerequisites diagnostics; never serialize exception messages or inputs."""

import re
from contextlib import contextmanager

from phase4_contract import OperationFailure

METHODS = {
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


def error_code(error):
    from botocore import exceptions

    if isinstance(error, exceptions.ClientError):
        code = error.response.get("Error", {}).get("Code")
        return code if isinstance(code, str) and code in CODES else "UnrecognizedAwsError"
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


@contextmanager
def operation(label):
    if label not in LABELS:
        raise ValueError("unreviewed_diagnostic_operation")
    try:
        yield
    except DiagnosticFailure:
        raise
    except ValueError as error:
        if re.fullmatch(r"[a-z0-9_]+", str(error)):
            raise  # Preserve existing fixed guard labels.
        raise DiagnosticFailure(label, error) from None
    except Exception as error:
        raise DiagnosticFailure(label, error) from None


class DiagnosticClient:
    def __init__(self, client, service):
        self.client = client
        self.service = service

    def __getattr__(self, method):
        if method == "get_paginator" and self.service == "cloudformation":

            def paginator(name):
                if name != "list_exports":
                    raise ValueError("unreviewed_diagnostic_operation")
                client = self.client

                class Pages:
                    def paginate(self, **kwargs):
                        with operation("cloudformation.list_exports"):
                            yield from client.get_paginator(name).paginate(**kwargs)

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

    def client(self, service, **kwargs):
        if service not in METHODS:
            raise ValueError("unreviewed_diagnostic_service")
        # Client construction (credentials, models, TLS setup) can itself fail.
        with operation("prerequisites.session"):
            return DiagnosticClient(self.session.client(service, **kwargs), service)
