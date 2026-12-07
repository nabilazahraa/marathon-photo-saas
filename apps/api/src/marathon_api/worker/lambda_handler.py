"""SQS Lambda entrypoints. Importing this module performs no AWS or DB calls."""

import json
import os
from functools import lru_cache
from typing import Any

from pydantic import SecretStr
from sqlalchemy import URL, make_url

from marathon_api.database import WorkerDatabase
from marathon_api.storage import S3Storage, _redact_storage_logs
from marathon_api.worker.bib_ocr import BibOCRProcessor
from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.face_index import FacePipelineWorker
from marathon_api.worker.face_provider import RekognitionFaceProvider
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.preview_storage import PreviewWorkerSettings
from marathon_api.worker.previews import PreviewProcessor
from marathon_api.worker.queue import Queue, SQSQueue
from marathon_api.worker.recognition import RekognitionRecognition
from marathon_api.worker.runtime import Worker

BatchResponse = dict[str, list[dict[str, str]]]


def batch_handler(
    event: object,
    worker: Worker,
    queue: Queue,
    *,
    source_arn: str,
    dead_letter: bool = False,
    context: Any = None,
) -> BatchResponse:
    records = _records(event)
    failures = []
    for record in records:
        failed = True
        try:
            if record.get("eventSource") != "aws:sqs" or record.get("eventSourceARN") != source_arn:
                raise ValueError("invalid_source")
            if context is not None and context.get_remaining_time_in_millis() < 15000:
                raise ValueError("invocation_budget_exhausted")
            body = record.get("body")
            receipt = record.get("receiptHandle")
            if not isinstance(body, str) or len(body) > 1024:
                raise ValueError("invalid_message")
            if not isinstance(receipt, str) or not receipt:
                raise ValueError("invalid_receipt")
            message = ProcessingMessage.model_validate_json(body)
            outcome = (
                worker.reconcile_dead_letter(message) if dead_letter else worker.process(message)
            )
            failed = outcome.state != "completed"
            if failed:
                queue.defer(receipt, outcome.delay_seconds)
        except Exception:
            # Never serialize/log input, exceptions, SQL, receipt handles or SDK errors.
            pass
        if failed:
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


def _records(event: object) -> list[dict[str, Any]]:
    if not isinstance(event, dict) or not isinstance(event.get("Records"), list):
        raise RuntimeError("invalid_queue_event")
    records = event["Records"]
    validated: list[dict[str, Any]] = []
    ids: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise RuntimeError("invalid_queue_event")
        identifier = record.get("messageId")
        if not isinstance(identifier, str) or not identifier or identifier in ids:
            raise RuntimeError("invalid_queue_event")
        ids.add(identifier)
        validated.append(record)
    return validated


def _secret_dsn(client: Any) -> str:
    secret = json.loads(
        client.get_secret_value(SecretId=os.environ["MARATHON_WORKER_SECRET_ARN"])["SecretString"]
    )
    # P3-002 generates username/password/dbname, but deliberately no connection host.
    return URL.create(
        "postgresql+psycopg",
        username=secret["username"],
        password=secret["password"],
        host=os.environ["MARATHON_WORKER_DB_HOST"],
        port=int(os.environ.get("MARATHON_WORKER_DB_PORT", "5432")),
        database=secret["dbname"],
        query={
            "sslmode": "verify-full",
            "sslrootcert": os.environ["MARATHON_WORKER_DB_SSLROOTCERT"],
        },
    ).render_as_string(hide_password=False)


def _loopback_dsn(dsn: str) -> bool:
    try:
        url = make_url(dsn)
    except Exception:
        return False
    # Query parameters such as host/hostaddr/service override the URL host in libpq.
    if url.query:
        return False
    return url.host in {"localhost", "127.0.0.1", "::1"}


@lru_cache(maxsize=1)
def _runtime() -> tuple[Worker, SQSQueue, str, SQSQueue | None, str]:
    import boto3  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]

    _redact_storage_logs()
    config = Config(
        connect_timeout=3,
        read_timeout=10,
        retries={"max_attempts": 2},
        ignore_configured_endpoint_urls=True,
    )
    dsn = os.environ.get("MARATHON_WORKER_DSN")
    if dsn and (os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or not _loopback_dsn(dsn)):
        # Deployed workers read credentials from Secrets Manager with verify-full TLS.
        # A plain environment DSN is accepted only for local loopback testing.
        raise RuntimeError("worker_configuration_unavailable")
    if not dsn:
        dsn = _secret_dsn(boto3.client("secretsmanager", config=config))
    settings = PreviewWorkerSettings(worker_dsn=SecretStr(dsn))
    if (
        not settings.worker_queue_url
        or not settings.worker_queue_arn
        or not settings.originals_bucket
    ):
        raise RuntimeError("worker_configuration_unavailable")
    sqs = boto3.client("sqs", config=config)
    queue = SQSQueue(sqs, settings.worker_queue_url)
    dlq = SQSQueue(sqs, settings.worker_dlq_url) if settings.worker_dlq_url else None
    database = WorkerDatabase(settings)
    # Preview and isolated DetectText OCR processors share the fenced runtime.
    s3 = boto3.client("s3", region_name=settings.aws_region, config=config)
    processor = PreviewProcessor(
        database,
        lambda org, event: S3OriginalStore(s3, settings.originals_bucket, org, event),
        lambda org, event: S3Storage(
            settings.originals_bucket, settings.previews_bucket, org, event, client=s3
        ),
    )
    rekognition = boto3.client("rekognition", region_name=settings.aws_region, config=config)
    recognition = RekognitionRecognition(rekognition)
    bib_processor = BibOCRProcessor(
        database,
        lambda org, event: S3OriginalStore(s3, settings.originals_bucket, org, event),
        recognition,
    )
    # P4-003: face jobs pass only the attested-event gate; on hosted stacks no
    # service can record an attestation until P4-004, so every face job still
    # dead-letters as biometrics_disabled.
    worker = FacePipelineWorker(
        database,
        {"preview": processor, "bib_ocr": bib_processor},
        queue,
        lambda org, event: S3OriginalStore(s3, settings.originals_bucket, org, event),
        RekognitionFaceProvider(rekognition),
        lease_seconds=settings.worker_lease_seconds,
        max_attempts=settings.worker_max_attempts,
        backoff_seconds=settings.worker_backoff_seconds,
        backoff_cap_seconds=settings.worker_backoff_cap_seconds,
    )
    return worker, queue, settings.worker_queue_arn, dlq, settings.worker_dlq_arn


def _invoke(event: object, context: Any, *, dead_letter: bool) -> BatchResponse:
    records = _records(event)
    try:
        worker, queue, arn, dlq, dlq_arn = _runtime()
        if dead_letter:
            if dlq is None or not dlq_arn:
                raise RuntimeError("worker_configuration_unavailable")
            queue, arn = dlq, dlq_arn
        return batch_handler(
            event, worker, queue, source_arn=arn, dead_letter=dead_letter, context=context
        )
    except Exception:
        return {"batchItemFailures": [{"itemIdentifier": r["messageId"]} for r in records]}


def handler(event: object, context: Any) -> dict[str, Any]:
    # Only trusted Lambda invokers/schedulers may supply this envelope. SQS payloads
    # are always inside Records and cannot select this path through message.body.
    if isinstance(event, dict) and event.get("source") == "marathon.photo.recovery":
        from marathon_api.worker.reconcile import recovery_handler

        if set(event) != {"source", "detail"}:
            raise RuntimeError("invalid_recovery_event")
        return recovery_handler(event["detail"], context)
    return _invoke(event, context, dead_letter=False)


def dead_letter_handler(event: object, context: Any) -> BatchResponse:
    return _invoke(event, context, dead_letter=True)
