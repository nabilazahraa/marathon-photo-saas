"""worker/failures.py logs only class names, fixed labels and the step; never messages."""

import logging

import pytest
from sqlalchemy.exc import ProgrammingError

from marathon_api.worker.failures import describe, note_failure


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
