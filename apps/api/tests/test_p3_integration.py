"""Shared Phase 3 configuration must preserve separate API and worker credentials."""

import os
from unittest.mock import Mock
from uuid import uuid4

import pytest

from marathon_api.settings import Settings, WorkerSettings
from marathon_api.storage import LocalDiskStorage, S3Storage, create_storage
from marathon_api.worker.queue import SQSQueue


@pytest.mark.parametrize("backend", ["local", "s3"])
def test_storage_and_worker_share_environment_without_credential_coupling(
    backend, tmp_path, monkeypatch
):
    # The same deployment/local file is read independently by the two processes.
    config = tmp_path / ".env"
    config.write_text(
        "MARATHON_APP_DSN=postgresql://synthetic_app@localhost/test\n"
        "MARATHON_IDENTITY_DSN=postgresql://synthetic_identity@localhost/test\n"
        "MARATHON_PUBLIC_DSN=\n"
        'MARATHON_LOCATOR_KEYS={"local":"' + "s" * 32 + '"}\n'
        "MARATHON_WORKER_DSN=postgresql://synthetic_worker@localhost/test\n"
        "MARATHON_WORKER_QUEUE_URL=https://sqs.us-east-1.amazonaws.com/000000000000/synthetic\n"
        "MARATHON_WORKER_QUEUE_ARN=arn:aws:sqs:us-east-1:000000000000:synthetic\n"
        f"MARATHON_OBJECT_STORAGE_BACKEND={backend}\n"
        "MARATHON_ORIGINALS_BUCKET=synthetic-originals\n"
        "MARATHON_PREVIEWS_BUCKET=synthetic-previews\n"
        "MARATHON_AWS_REGION=us-east-1\n"
        f"MARATHON_BRANDING_STORAGE_DIR={tmp_path.as_posix() if backend == 'local' else ''}\n",
        encoding="utf-8",
    )
    # Harness credentials must never be used by this isolated configuration check.
    for name in list(os.environ):
        if name.startswith("MARATHON_"):
            monkeypatch.delenv(name)
    sdk = Mock()
    factory = Mock(return_value=sdk)
    monkeypatch.setattr("boto3.client", factory)
    api_settings = Settings(_env_file=config)
    worker_settings = WorkerSettings(_env_file=config)
    store = create_storage(api_settings, uuid4(), uuid4(), purpose="preview")
    assert isinstance(store, LocalDiskStorage if backend == "local" else S3Storage)
    assert worker_settings.worker_dsn.get_secret_value() == (
        "postgresql://synthetic_worker@localhost/test"
    )
    assert not hasattr(worker_settings, "app_dsn")
    assert not hasattr(api_settings, "worker_dsn")
    queue = SQSQueue(sdk, worker_settings.worker_queue_url)
    queue.defer("synthetic-receipt", worker_settings.worker_backoff_seconds)
    sdk.change_message_visibility.assert_called_once_with(
        QueueUrl=worker_settings.worker_queue_url,
        ReceiptHandle="synthetic-receipt",
        VisibilityTimeout=5,
    )
    if backend == "local":
        factory.assert_not_called()
    else:
        factory.assert_called_once()
        assert factory.call_args.args == ("s3",)


def test_worker_configuration_still_loads_without_api_or_storage_credentials(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("MARATHON_"):
            monkeypatch.delenv(name)
    config = tmp_path / ".env"
    config.write_text(
        "MARATHON_WORKER_DSN=postgresql://synthetic_worker@localhost/test\n",
        encoding="utf-8",
    )
    settings = WorkerSettings(_env_file=config)
    assert settings.worker_max_attempts == 5
