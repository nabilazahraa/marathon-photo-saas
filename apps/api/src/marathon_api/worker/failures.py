"""One log line for an unexpected worker failure, so `processing_failed` can be diagnosed.

The worker still stores and returns only fixed codes. This adds a warning with the step,
the exception's class name (and the driver error's class name under a SQLAlchemy wrapper)
and, for the worker's own fixed labels (LABELS, for example ``ValueError(
"original_scope_unavailable")``), that label. It never logs an exception's message, SQL text,
object keys, identifiers, photo data or tracebacks: those may carry participant data.
"""

import logging
import re

_log = logging.getLogger("marathon.worker.failures")
# The worker's own fixed labels (the literal messages of its ValueError and RuntimeError
# raises; tests/test_worker_failures.py fails when a new one is not listed). Any other message
# is never logged, however harmless it looks.
LABELS = frozenset(
    {
        "bib_evidence_unavailable",
        "bib_rules_unavailable",
        "bib_source_changed",
        "cleanup_claim_unavailable",
        "cleanup_lease_unavailable",
        "cleanup_protected",
        "cleanup_scope_unavailable",
        "cleanup_unavailable",
        "existing_variant_unavailable",
        "face_index_unavailable",
        "face_retention_unavailable",
        "invalid_bib_job",
        "invalid_cleanup_limit",
        "invalid_clock_advance",
        "invalid_dispatch_limit",
        "invalid_face_job",
        "invalid_face_retention_scope_limit",
        "invalid_job_configuration",
        "invalid_message",
        "invalid_preview_job",
        "invalid_purge_limit",
        "invalid_purge_scope_limit",
        "invalid_queue_event",
        "invalid_receipt",
        "invalid_recovery_event",
        "invalid_recovery_limit",
        "invalid_rematch_version",
        "invalid_source",
        "invalid_source_filename",
        "invalid_worker_configuration",
        "invocation_budget_exhausted",
        "job_unavailable",
        "lease_lost",
        "local_queue_requires_test_configuration",
        "original_changed",
        "original_identity_conflict",
        "original_scope_unavailable",
        "photo_unavailable",
        "preview_source_changed",
        "purge_claim_unavailable",
        "purge_lease_unavailable",
        "purge_unavailable",
        "recognition_image_unavailable",
        "recovery_unavailable",
        "validation_unavailable",
        "watermark_font_unavailable",
        "watermark_name_unavailable",
        "worker_configuration_unavailable",
    }
)
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
STEPS = frozenset(
    {
        "validation_read",
        "validation_commit",
        "validation_claim",
        "cleanup",
        "publication",
        "dead_letter",
        "job_claim",
        "job_process",
        "job_fail",
    }
)


def describe(error: BaseException) -> str:
    """Fixed, non-sensitive words for `error`: class names and the worker's own labels."""
    name = type(error).__name__
    parts = [f"error={name if _NAME.fullmatch(name) else 'Exception'}"]
    cause = getattr(error, "orig", None)
    if isinstance(cause, BaseException):
        cause_name = type(cause).__name__
        if _NAME.fullmatch(cause_name):
            parts.append(f"cause={cause_name}")
    if type(error) in {ValueError, RuntimeError}:
        text = str(error)
        if text in LABELS:
            parts.append(f"label={text}")
    return " ".join(parts)


def note_failure(step: str, error: BaseException) -> None:
    """Log one fixed-vocabulary warning; logging itself never raises into the worker."""
    try:
        _log.warning(
            "worker_step_failed step=%s %s",
            step if step in STEPS else "unknown",
            describe(error),
        )
    except Exception:  # noqa: BLE001  (diagnostics must not change the outcome)
        pass
