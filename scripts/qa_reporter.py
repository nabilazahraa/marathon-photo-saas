"""Opt-in pytest diagnostics without SQL, parameter values, credentials or test params."""

import json
import os
import re
from pathlib import Path

import pytest

_seen: set[tuple[str, str]] = set()


def _record(value: dict[str, object]) -> None:
    target = os.environ.get("MARATHON_QA_REPORT")
    if target:
        with Path(target).open("a", encoding="utf-8") as report:
            report.write(json.dumps(value) + "\n")


def _category(message: str) -> str:
    for fragment, category in (
        ("10055", "SOCKET_RESOURCE"),
        ("not enough buffer space", "SOCKET_RESOURCE"),
        ("could not create socket", "SOCKET_RESOURCE"),
        ("address already in use", "SOCKET_RESOURCE"),
        ("timeout", "CONNECT_TIMEOUT"),
        ("too many clients", "CONNECTION_LIMIT"),
        ("remaining connection slots", "CONNECTION_LIMIT"),
        ("connection refused", "CONNECTION_REFUSED"),
        ("server closed", "SERVER_CLOSED"),
        ("password authentication", "AUTHENTICATION"),
        ("must be owner", "OWNER_REQUIRED"),
        ("permission denied for schema", "SCHEMA_PERMISSION"),
        ("permission denied for table", "TABLE_PERMISSION"),
        ("access is denied", "FILESYSTEM_PERMISSION"),
    ):
        if fragment in message.lower():
            return category
    return "UNCLASSIFIED"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not report.failed:
        return
    key = (item.nodeid, report.when)
    _seen.add(key)
    error = getattr(call.excinfo.value, "orig", call.excinfo.value) if call.excinfo else None
    state = str(getattr(error, "sqlstate", "NONE"))
    if not re.fullmatch("[A-Z0-9]{4,5}", state):
        state = "NONE"
    frames = [
        frame
        for frame in (call.excinfo.traceback if call.excinfo else [])
        if any(
            part in str(frame.path).replace("\\", "/")
            for part in ("/src/", "/tests/", "/migrations/")
        )
    ]
    frame = frames[-1] if frames else None
    value = {
        "event": "failure",
        "test": item.nodeid.split("[")[0],
        "phase": report.when,
        "kind": type(error).__name__,
        "sqlstate": state,
        "category": _category(str(error) + " " + str(report.longrepr)),
        "file": frame.path.name if frame else Path(item.path).name,
        "line": frame.lineno + 1 if frame else 0,
    }
    _record(value)
    terminal = item.config.pluginmanager.get_plugin("terminalreporter")
    terminal.ensure_newline()
    terminal.write_line("QA_DIAGNOSTIC " + json.dumps(value))


def pytest_runtest_logreport(report):
    if report.failed and (report.nodeid, report.when) not in _seen:
        _record(
            {
                "event": "failure_without_exception",
                "test": report.nodeid.split("[")[0],
                "phase": report.when,
                "category": _category(str(report.longrepr)),
            }
        )
