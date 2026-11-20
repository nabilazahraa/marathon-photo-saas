"""Identifier-only wire contract. Queue data never supplies processing authority."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ProcessingMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    organization_id: UUID
    event_id: UUID
    job_id: UUID


class ErrorCode(StrEnum):
    PROCESSING_FAILED = "processing_failed"
    BIB_REMATCH_BLOCKED = "bib_rematch_blocked"
    PROCESSOR_UNAVAILABLE = "processor_unavailable"
    BIOMETRICS_DISABLED = "biometrics_disabled"
    RETRIES_EXHAUSTED = "retries_exhausted"
    TRANSPORT_EXHAUSTED = "transport_exhausted"


class ProcessingFailure(RuntimeError):
    """Only an enumerated code may leave a processor failure boundary."""

    def __init__(self, code: ErrorCode):
        self.code = code
        super().__init__(code.value)


@dataclass(frozen=True)
class Job:
    message: ProcessingMessage
    photo_id: UUID
    job_kind: str
    processing_version: int
    attempt_count: int
    lease_owner: str

    @property
    def idempotency_key(self) -> tuple[UUID, str, int]:
        return self.photo_id, self.job_kind, self.processing_version


@dataclass(frozen=True)
class Outcome:
    state: Literal["completed", "retry", "dead_letter"]
    delay_seconds: int = 0
