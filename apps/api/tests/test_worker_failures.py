"""worker/failures.py logs only class names, fixed labels and the step; never messages."""

import logging
import re
from pathlib import Path

import pytest
from sqlalchemy.exc import ProgrammingError

from marathon_api.worker import failures
from marathon_api.worker.failures import LABELS, describe, note_failure


class UndefinedColumn(Exception):
    pass


def test_fixed_label_of_the_workers_own_value_error_is_kept() -> None:
    assert describe(ValueError("original_scope_unavailable")) == (
        "error=ValueError label=original_scope_unavailable"
    )
    assert describe(RuntimeError("lease_lost")) == "error=RuntimeError label=lease_lost"


@pytest.mark.parametrize(
    "error",
    [
        ValueError("runner@example.invalid not found"),
        RuntimeError("orgs/1/events/2/originals/abc.jpg"),
        ValueError("Original_Scope"),
        KeyError("original_scope_unavailable"),
        ValueError("x" * 65),
        # Snake_case that is not one of the worker's labels (an id, a name, a hex digest).
        ValueError("smith"),
        ValueError("a" + "0" * 63),
        RuntimeError("original_scope_unavailable_x"),
    ],
)
def test_messages_that_are_not_fixed_labels_are_never_described(error: Exception) -> None:
    text = describe(error)
    assert text == f"error={type(error).__name__}"


def test_sqlalchemy_wrapper_names_the_driver_error_class_without_sql_or_parameters() -> None:
    error = ProgrammingError(
        "SELECT secret FROM marathon.photos WHERE email=%(e)s",
        {"e": "runner@example.invalid"},
        UndefinedColumn('column "secret" does not exist'),
    )
    assert describe(error) == "error=ProgrammingError cause=UndefinedColumn"


def test_note_failure_logs_one_fixed_warning(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger="marathon.worker.failures")
    note_failure("validation_commit", ValueError("original_scope_unavailable"))
    note_failure("not a step", ValueError("photos/abc.jpg"))
    messages = [r.getMessage() for r in caplog.records]
    assert messages == [
        "worker_step_failed step=validation_commit error=ValueError "
        "label=original_scope_unavailable",
        "worker_step_failed step=unknown error=ValueError",
    ]
    assert all(r.exc_info is None for r in caplog.records)


class LabelError(ValueError):
    pass


def test_only_exact_value_and_runtime_errors_carry_a_label() -> None:
    assert describe(LabelError("lease_lost")) == "error=LabelError"
    assert describe(KeyError("lease_lost")) == "error=KeyError"


def test_odd_class_names_are_not_logged() -> None:
    odd = type("Bad Name!", (Exception,), {})
    assert describe(odd()) == "error=Exception"
    cause = type("Odd Cause", (Exception,), {})
    wrapped = Exception()
    wrapped.orig = cause()  # type: ignore[attr-defined]
    assert describe(wrapped) == "error=Exception"


def test_note_failure_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("log sink down")

    monkeypatch.setattr(failures._log, "warning", broken)
    note_failure("job_process", ValueError("lease_lost"))


def test_every_literal_label_the_worker_raises_is_listed() -> None:
    root = Path(failures.__file__).resolve().parent
    raised = set()
    for path in root.glob("*.py"):
        raised |= set(
            re.findall(r'(?:ValueError|RuntimeError)\("([a-z][a-z0-9_]*)"\)', path.read_text())
        )
    assert raised <= LABELS, sorted(raised - LABELS)


def test_unexpected_failures_are_noted_where_the_worker_swallows_them() -> None:
    root = Path(failures.__file__).resolve().parent
    pipeline = (root / "pipeline.py").read_text()
    runtime = (root / "runtime.py").read_text()
    for step in ("validation_read", "validation_commit", "cleanup", "publication", "dead_letter"):
        assert f'note_failure("{step}", exc)' in pipeline, step
    for step in ("job_claim", "job_process", "job_fail"):
        assert f'note_failure("{step}", exc)' in runtime, step
