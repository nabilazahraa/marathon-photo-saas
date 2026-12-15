"""One log line for an unexpected worker failure, so `processing_failed` can be diagnosed.

The worker still stores and returns only fixed codes. This adds a warning with the step,
the exception's class name (and the driver error's class name under a SQLAlchemy wrapper)
and, for the worker's own fixed snake_case labels (for example ``ValueError(
"original_scope_unavailable")``), that label. It never logs an exception's message, SQL text,
object keys, identifiers, photo data or tracebacks: those may carry participant data.
"""

import logging
import re

_log = logging.getLogger("marathon.worker.failures")
_LABEL = re.compile(r"[a-z][a-z0-9_]{0,63}")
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
        if _LABEL.fullmatch(text):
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
