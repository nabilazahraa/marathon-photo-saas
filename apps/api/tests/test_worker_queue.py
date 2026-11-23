"""P3-005 transport checks: no AWS account, credentials, or network required."""

import json
from uuid import uuid4

import pytest

from marathon_api.worker.contracts import Outcome, ProcessingMessage
from marathon_api.worker.lambda_handler import batch_handler, handler
from marathon_api.worker.queue import LocalQueue, QueueError, SQSQueue


def message():
    return ProcessingMessage(organization_id=uuid4(), event_id=uuid4(), job_id=uuid4())


class SDK:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def send_message(self, **kwargs):
        if self.fail:
            raise RuntimeError("synthetic-private-sdk-error")
        self.calls.append(kwargs)

    def change_message_visibility(self, **kwargs):
        self.send_message(**kwargs)


def test_sqs_identifier_only_contract_and_visibility():
    sdk = SDK()
    queue = SQSQueue(sdk, "https://sqs.us-east-1.amazonaws.com/000000000000/synthetic")
    msg = message()
    queue.send(msg)
    assert json.loads(sdk.calls[0]["MessageBody"]) == msg.model_dump(mode="json")
    queue.defer("synthetic-receipt", 999999)
    assert sdk.calls[1]["VisibilityTimeout"] == 43200


@pytest.mark.parametrize("operation", ["send", "defer"])
def test_sdk_errors_have_no_sensitive_context(operation):
    queue = SQSQueue(SDK(fail=True), "synthetic")
    with pytest.raises(QueueError) as error:
        queue.send(message()) if operation == "send" else queue.defer("synthetic", 5)
    assert str(error.value) == "queue_unavailable"
    assert error.value.__context__ is None


def test_local_redrive_visibility_and_stale_receipts():
    queue = LocalQueue(environment="test", max_receives=2)
    queue.send(message())
    first = queue.receive()
    assert len(first["Records"]) == 1
    assert not queue.receive()["Records"]
    queue.advance(720)
    second = queue.receive()
    assert second["Records"][0]["receiptHandle"] != first["Records"][0]["receiptHandle"]
    with pytest.raises(QueueError):
        queue.defer(first["Records"][0]["receiptHandle"], 1)
    queue.settle(first, {"batchItemFailures": []})
    assert len(queue.messages) == 1
    queue.advance(720)
    assert not queue.receive()["Records"]
    assert len(queue.dead_letters) == 1


def test_local_queue_never_available_in_runtime():
    with pytest.raises(ValueError):
        LocalQueue(environment="production")


class WorkerDouble:
    def process(self, msg):
        return Outcome("completed")


def test_malformed_message_does_not_block_other_records(caplog):
    queue = LocalQueue(environment="test")
    queue.send(message())
    queue.send(message())
    event = queue.receive()
    event["Records"][0]["body"] = '{"sensitive":"synthetic-private-value"}'
    response = batch_handler(event, WorkerDouble(), queue, source_arn="local:test")
    assert response == {"batchItemFailures": [{"itemIdentifier": event["Records"][0]["messageId"]}]}
    assert "synthetic-private-value" not in caplog.text


def test_source_validation_and_remaining_budget():
    queue = LocalQueue(environment="test")
    queue.send(message())
    event = queue.receive()
    assert (
        len(batch_handler(event, WorkerDouble(), queue, source_arn="wrong")["batchItemFailures"])
        == 1
    )

    class Context:
        def get_remaining_time_in_millis(self):
            return 100

    assert (
        len(
            batch_handler(event, WorkerDouble(), queue, source_arn="local:test", context=Context())[
                "batchItemFailures"
            ]
        )
        == 1
    )


@pytest.mark.parametrize("event", [{}, {"Records": [{}]}, {"Records": [None]}])
def test_unidentifiable_event_fails_closed(event):
    with pytest.raises(RuntimeError, match="invalid_queue_event"):
        handler(event, None)


def test_lambda_startup_failure_reports_all_records_without_sdk_errors(monkeypatch, caplog):
    import marathon_api.worker.lambda_handler as entry

    def fail():
        raise RuntimeError("synthetic-private-startup-error")

    monkeypatch.setattr(entry, "_runtime", fail)
    queue = LocalQueue(environment="test")
    queue.send(message())
    event = queue.receive()
    assert entry.handler(event, None) == {
        "batchItemFailures": [{"itemIdentifier": event["Records"][0]["messageId"]}]
    }
    assert "synthetic-private-startup-error" not in caplog.text


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://synthetic_worker:synthetic@db.example.invalid:5432/marathon",
        "postgresql://synthetic_worker:synthetic@10.0.0.5/marathon?sslmode=prefer",
        "not a dsn",
        "postgresql+psycopg://u:p@localhost/db?host=db.example.invalid",
        "postgresql+psycopg://u:p@localhost/db?hostaddr=10.0.0.1",
        "postgresql+psycopg://u:p@localhost/db?host=/tmp",
        "postgresql+psycopg://u:p@localhost/db?service=synthetic",
    ],
)
def test_lambda_rejects_non_loopback_environment_dsn(monkeypatch, dsn):
    """P3-005 M1: deployed workers must use the Secrets Manager verify-full path."""
    import marathon_api.worker.lambda_handler as entry

    monkeypatch.setenv("MARATHON_WORKER_DSN", dsn)
    entry._runtime.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="worker_configuration_unavailable"):
            entry._runtime()
    finally:
        entry._runtime.cache_clear()


def test_lambda_loopback_dsn_detection():
    import marathon_api.worker.lambda_handler as entry

    assert entry._loopback_dsn("postgresql://u:p@localhost/marathon_photo_test_x")
    assert entry._loopback_dsn("postgresql+psycopg://u:p@127.0.0.1:5432/x")
    assert not entry._loopback_dsn("postgresql://u:p@localhost.example.invalid/x")
    assert not entry._loopback_dsn("postgresql://u:p@/x?host=/tmp")
    assert not entry._loopback_dsn("postgresql://u:p@localhost/x?sslmode=disable")


def test_lambda_rejects_environment_dsn_inside_lambda(monkeypatch):
    import marathon_api.worker.lambda_handler as entry

    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "synthetic-worker")
    monkeypatch.setenv("MARATHON_WORKER_DSN", "postgresql://u:p@localhost/marathon_photo_test_x")
    entry._runtime.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="worker_configuration_unavailable"):
            entry._runtime()
    finally:
        entry._runtime.cache_clear()


def test_worker_settings_bound_retry_configuration():
    from marathon_api.settings import WorkerSettings

    for kwargs in (
        {"worker_max_attempts": 6},
        {"worker_backoff_seconds": 10, "worker_backoff_cap_seconds": 5},
    ):
        with pytest.raises(ValueError):
            WorkerSettings(
                _env_file=None, worker_dsn="postgresql://synthetic@localhost/test", **kwargs
            )


def test_secret_manager_uses_worker_secret_and_verified_tls(monkeypatch):
    from marathon_api.worker.lambda_handler import _secret_dsn

    class Secret:
        def get_secret_value(self, **kwargs):
            assert kwargs == {"SecretId": "synthetic-worker-secret"}
            return {
                "SecretString": json.dumps(
                    {
                        "username": "marathon_worker",
                        "password": "synthetic:/@value",
                        "dbname": "marathon_photo_test_synthetic",
                    }
                )
            }

    monkeypatch.setenv("MARATHON_WORKER_SECRET_ARN", "synthetic-worker-secret")
    monkeypatch.setenv("MARATHON_WORKER_DB_HOST", "db.synthetic.invalid")
    monkeypatch.setenv("MARATHON_WORKER_DB_SSLROOTCERT", "/synthetic/ca.pem")
    from sqlalchemy.engine import make_url

    url = make_url(_secret_dsn(Secret()))
    assert url.username == "marathon_worker" and url.password == "synthetic:/@value"
    assert url.query["sslmode"] == "verify-full"
    assert url.query["sslrootcert"] == "/synthetic/ca.pem"


def test_p3_002_secret_builds_hostname_verified_worker_connection(monkeypatch):
    from sqlalchemy.engine import make_url

    from marathon_api.worker.lambda_handler import _secret_dsn

    password = uuid4().hex

    class Secrets:
        def get_secret_value(self, **kwargs):
            assert kwargs == {"SecretId": "synthetic-worker-secret"}
            return {
                "SecretString": json.dumps(
                    {
                        "username": "marathon_worker",
                        "password": password,
                        "dbname": "marathon_photo_dev",
                    }
                )
            }

    monkeypatch.setenv("MARATHON_WORKER_SECRET_ARN", "synthetic-worker-secret")
    monkeypatch.setenv("MARATHON_WORKER_DB_HOST", "database.example.invalid")
    monkeypatch.setenv("MARATHON_WORKER_DB_SSLROOTCERT", "synthetic-ca.pem")
    url = make_url(_secret_dsn(Secrets()))
    assert url.username == "marathon_worker" and url.password == password
    assert url.host == "database.example.invalid"
    assert url.query == {"sslmode": "verify-full", "sslrootcert": "synthetic-ca.pem"}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"worker_max_attempts": 6},
        {"worker_lease_seconds": 0},
        {"worker_backoff_seconds": 10, "worker_backoff_cap_seconds": 5},
    ],
)
def test_worker_settings_reject_unsafe_retry_configuration(kwargs):
    from pydantic import ValidationError

    from marathon_api.settings import WorkerSettings

    with pytest.raises(ValidationError):
        WorkerSettings(
            _env_file=None, worker_dsn="postgresql://synthetic@127.0.0.1/synthetic", **kwargs
        )
