"""P4-P6 shared contract: task router registration, email sender, migration check."""

import importlib
import importlib.util
from pathlib import Path

import pytest
from fastapi import APIRouter
from pydantic import ValidationError

from marathon_api import main as main_module
from marathon_api.email_sender import (
    EmailDeliveryError,
    EmailMessage,
    InMemoryEmailSender,
    SesEmailSender,
    configured_email_sender,
)
from marathon_api.main import create_app
from marathon_api.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
TASK_ROUTERS = [
    "participant_gallery",
    "face",
    "privacy_staff",
    "orders",
    "payment_webhooks",
    "entitlements",
    "invoices",
    "merchant_accounts",
]


def config(**changes):
    values = dict(
        environment="test",
        app_dsn="postgresql://scoped_app@localhost/marathon_photo_test_unit",
        identity_dsn="postgresql://scoped_identity@localhost/marathon_photo_test_unit",
        locator_keys={"current": "x" * 48},
        locator_active_kid="current",
    )
    return Settings(_env_file=None, **(values | changes))


@pytest.mark.parametrize("name", TASK_ROUTERS)
def test_task_routers_are_registered(name):
    # Registration only: tracks fill these routers without editing this file. That the
    # contract PR itself added no paths is recorded in its PR (OpenAPI path set unchanged).
    module = importlib.import_module(f"marathon_api.routers.{name}")
    assert isinstance(module.router, APIRouter)
    assert f"app.include_router({name}.router)" in Path(main_module.__file__).read_text()


@pytest.mark.parametrize(
    "changes",
    [
        {"email_sender_address": "not-an-address"},
        {"email_sender_address": "a@b.invalid\r\nBcc: c@d.invalid"},
        {"email_sender_address": "Name <a@b.invalid>"},
        {"email_sender_address": "a@b.invalid", "ses_configuration_set": "bad name"},
        {"ses_configuration_set": "marathon-dev"},
    ],
)
def test_email_settings_fail_closed(changes):
    with pytest.raises(ValidationError):
        config(**changes)


def test_email_sender_selection():
    assert isinstance(configured_email_sender(config()), InMemoryEmailSender)
    assert configured_email_sender(config(environment="development")) is None
    ses = configured_email_sender(
        config(
            environment="development",
            email_sender_address="no-reply@example.invalid",
            ses_configuration_set="marathon-dev",
        )
    )
    assert isinstance(ses, SesEmailSender)
    assert ses.configuration_set == "marathon-dev"


class _FakeSes:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.requests: list[dict[str, object]] = []

    def send_email(self, **request: object) -> None:
        if self.fail:
            raise RuntimeError(f"provider rejected {request}")
        self.requests.append(request)


def test_ses_sender_sends_one_plain_text_message_without_leaking():
    settings = config(
        environment="development",
        email_sender_address="no-reply@example.invalid",
        ses_configuration_set="marathon-dev",
    )
    message = EmailMessage(to="runner@example.invalid", subject="Code", text_body="123456")
    client = _FakeSes()
    SesEmailSender(settings, client).send(message)
    assert client.requests == [
        {
            "FromEmailAddress": "Fotosho <no-reply@example.invalid>",
            "Destination": {"ToAddresses": ["runner@example.invalid"]},
            "Content": {
                "Simple": {
                    "Subject": {"Data": "Code", "Charset": "UTF-8"},
                    "Body": {"Text": {"Data": "123456", "Charset": "UTF-8"}},
                }
            },
            "ConfigurationSetName": "marathon-dev",
        }
    ]
    with pytest.raises(EmailDeliveryError) as raised:
        SesEmailSender(settings, _FakeSes(fail=True)).send(message)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
    assert "runner@" not in str(raised.value) and "123456" not in str(raised.value)


def test_ses_sender_sets_reply_to_only_when_given():
    client = _FakeSes()
    settings = config(environment="development", email_sender_address="no-reply@example.invalid")
    to = "help@example.invalid"
    SesEmailSender(settings, client).send(EmailMessage(to, "Help", "x", "visitor@example.invalid"))
    assert client.requests[0]["ReplyToAddresses"] == ["visitor@example.invalid"]
    with pytest.raises(ValueError):
        EmailMessage(to, "Help", "x", "visitor@example.invalid\r\nBcc: other@example.invalid")
    assert "visitor@" not in repr(EmailMessage(to, "Help", "x", "visitor@example.invalid"))


def test_ses_sender_display_name_keeps_the_address_and_fails_generically():
    message = EmailMessage(to="runner@example.invalid", subject="Code", text_body="123456")
    plus = config(environment="development", email_sender_address="login+codes@example.invalid")
    client = _FakeSes()
    SesEmailSender(plus, client).send(message)
    assert client.requests[0]["FromEmailAddress"] == "Fotosho <login+codes@example.invalid>"
    accented = config(environment="development", email_sender_address="l\u00f6gin@example.invalid")
    unused = _FakeSes()
    with pytest.raises(EmailDeliveryError) as raised:
        SesEmailSender(accented, unused).send(message)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
    assert unused.requests == []


def test_fake_sender_is_test_only_and_records():
    with pytest.raises(RuntimeError):
        InMemoryEmailSender(config(environment="development"))
    sender = InMemoryEmailSender(config())
    message = EmailMessage(to="runner@example.invalid", subject="Code", text_body="123456")
    sender.send(message)
    assert sender.sent == [message]
    assert "runner@example.invalid" not in repr(message) and "123456" not in repr(message)


@pytest.mark.parametrize("field", ["to", "subject"])
def test_email_header_fields_reject_line_breaks(field):
    values = {"to": "runner@example.invalid", "subject": "Code", "text_body": "line\nbreaks ok"}
    with pytest.raises(ValueError):
        EmailMessage(**(values | {field: values[field] + "\r\nBcc: x@example.invalid"}))
    EmailMessage(**values)


def test_email_sender_injection_is_test_only():
    sender = InMemoryEmailSender(config())
    app = create_app(config(), email_sender=sender)
    assert app.state.context.email_sender is sender
    with pytest.raises(RuntimeError):
        create_app(config(environment="development"), email_sender=sender)


def load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_migrations", ROOT / "scripts/check_migrations.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_revision(folder: Path, name: str, revision: str, parent: str | None) -> None:
    (folder / "versions" / f"{name}.py").write_text(
        f"revision = {revision!r}\ndown_revision = {parent!r}\n", encoding="utf-8"
    )
    (folder / f"{name}.sql").write_text("SELECT 1;\n", encoding="utf-8")


@pytest.fixture
def migrations(tmp_path):
    (tmp_path / "versions").mkdir()
    write_revision(tmp_path, "0001_first", "0001", None)
    write_revision(tmp_path, "0002_second", "0002", "0001")
    return tmp_path


def test_migration_check_accepts_linear_history(migrations):
    assert load_checker().migration_errors(migrations) == ([], ["0002"])


def test_migration_check_rejects_two_heads(migrations):
    write_revision(migrations, "0003_track_a", "0003", "0002")
    write_revision(migrations, "0004_track_b", "0004", "0002")
    errors, heads = load_checker().migration_errors(migrations)
    assert heads == ["0003", "0004"]
    assert any("one Alembic head" in error for error in errors)


def test_migration_check_rejects_reused_number(migrations):
    write_revision(migrations, "0002_other", "0002", "0001")
    errors, _ = load_checker().migration_errors(migrations)
    assert any("0002 is used 2 times" in error for error in errors)


def test_migration_check_rejects_mismatched_and_missing_parent(migrations):
    write_revision(migrations, "0003_third", "0009", "0002")
    write_revision(migrations, "0004_fourth", "0004", "0007")
    errors, _ = load_checker().migration_errors(migrations)
    assert any("revision must be '0003'" in error for error in errors)
    assert any("parent 0007 does not exist" in error for error in errors)


def test_migration_check_reads_annotated_assignments(migrations):
    (migrations / "versions" / "0003_typed.py").write_text(
        'revision: str = "0003"\ndown_revision: str | None = "0002"\n', encoding="utf-8"
    )
    (migrations / "0003_typed.sql").write_text("SELECT 1;\n", encoding="utf-8")
    assert load_checker().migration_errors(migrations) == ([], ["0003"])


def test_migration_check_rejects_unpaired_files(migrations):
    (migrations / "0003_orphan.sql").write_text("SELECT 1;\n", encoding="utf-8")
    (migrations / "versions" / "0002_second.py").rename(migrations / "versions" / "0002_renamed.py")
    errors, _ = load_checker().migration_errors(migrations)
    assert any("0003_orphan: no matching versions/*.py" in error for error in errors)
    assert any("0002_second: no matching versions/*.py" in error for error in errors)
    assert any("0002_renamed: no matching *.sql" in error for error in errors)


def test_migration_check_requires_assignments(migrations):
    (migrations / "versions" / "0002_second.py").write_text("x = 1\n", encoding="utf-8")
    errors, _ = load_checker().migration_errors(migrations)
    assert any("assignment not found" in error for error in errors)


def test_repository_migrations_pass():
    errors, heads = load_checker().migration_errors(ROOT / "db/migrations")
    assert errors == [] and len(heads) == 1
