"""SQS producer/visibility adapter; native SQS redrive owns DLQ delivery."""

import math
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import uuid4

from marathon_api.worker.contracts import ProcessingMessage


class QueueError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("queue_unavailable")


class Queue(Protocol):
    def send(self, message: ProcessingMessage) -> None: ...
    def defer(self, receipt_handle: str, seconds: int) -> None: ...


class SQSQueue:
    def __init__(self, client: Any, queue_url: str):
        self.client = client
        self.queue_url = queue_url

    def send(self, message: ProcessingMessage) -> None:
        failed = False
        try:
            self.client.send_message(QueueUrl=self.queue_url, MessageBody=message.model_dump_json())
        except Exception:
            failed = True
        # Raise outside the except block: no SDK error/receipt/body in exception context.
        if failed:
            raise QueueError()

    def defer(self, receipt_handle: str, seconds: int) -> None:
        failed = False
        try:
            self.client.change_message_visibility(
                QueueUrl=self.queue_url,
                ReceiptHandle=receipt_handle,
                VisibilityTimeout=max(1, min(43200, seconds)),
            )
        except Exception:
            failed = True
        if failed:
            raise QueueError()


@dataclass
class LocalDelivery:
    message_id: str
    body: str
    visible_at: float
    receive_count: int = 0
    receipt_handle: str = ""


class LocalQueue:
    """Explicit test-only clock/receipt/redrive simulator; never a runtime fallback."""

    def __init__(self, *, environment: str, visibility_seconds: int = 720, max_receives: int = 5):
        if environment != "test" or visibility_seconds < 1 or max_receives < 1:
            raise ValueError("local_queue_requires_test_configuration")
        self.now = 0.0
        self.visibility_seconds = visibility_seconds
        self.max_receives = max_receives
        self.messages: list[LocalDelivery] = []
        self.dead_letters: list[LocalDelivery] = []

    def send(self, message: ProcessingMessage) -> None:
        self.messages.append(LocalDelivery(str(uuid4()), message.model_dump_json(), self.now))

    def advance(self, seconds: float) -> None:
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("invalid_clock_advance")
        self.now += seconds

    def receive(self, limit: int = 10) -> dict[str, list[dict[str, object]]]:
        records: list[dict[str, object]] = []
        for item in list(self.messages):
            if len(records) >= limit:
                break
            if item.visible_at > self.now:
                continue
            if item.receive_count >= self.max_receives:
                self.messages.remove(item)
                self.dead_letters.append(item)
                continue
            item.receive_count += 1
            item.receipt_handle = str(uuid4())
            item.visible_at = self.now + self.visibility_seconds
            records.append(
                {
                    "messageId": item.message_id,
                    "receiptHandle": item.receipt_handle,
                    "body": item.body,
                    "eventSource": "aws:sqs",
                    "eventSourceARN": "local:test",
                    "attributes": {"ApproximateReceiveCount": str(item.receive_count)},
                }
            )
        return {"Records": records}

    def defer(self, receipt_handle: str, seconds: int) -> None:
        for item in self.messages:
            if item.receipt_handle == receipt_handle and item.visible_at > self.now:
                item.visible_at = self.now + max(1, min(43200, seconds))
                return
        raise QueueError()

    def settle(self, event: dict[str, Any], response: dict[str, list[dict[str, str]]]) -> None:
        failed = {item["itemIdentifier"] for item in response["batchItemFailures"]}
        receipts = {
            record["receiptHandle"]
            for record in event["Records"]
            if record["messageId"] not in failed
        }
        self.messages[:] = [item for item in self.messages if item.receipt_handle not in receipts]
