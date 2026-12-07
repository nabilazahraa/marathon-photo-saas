"""Outbound email interface (P4-P6 shared contract). No AWS calls at import time.

Two implementations: an in-memory fake for tests and SES for the hosted stack. The SES
implementation is a stub until P4-001 (email OTP login) fills in delivery; P4-006 supplies
the sender address and configuration set through the hosted stack. Nothing sends yet.
"""

from dataclasses import dataclass, field
from typing import Protocol

from marathon_api.settings import Settings


@dataclass(frozen=True)
class EmailMessage:
    """One plain-text message. Recipient and body stay out of repr (and so out of logs)."""

    to: str = field(repr=False)
    subject: str
    text_body: str = field(repr=False)

    def __post_init__(self) -> None:
        # Header fields never carry line breaks, whichever SES API P4-001 uses.
        if any(c in value for value in (self.to, self.subject) for c in "\r\n"):
            raise ValueError("Email header fields must be single-line")


class EmailDeliveryError(Exception):
    """Generic delivery failure. Never carries the recipient, body or provider response."""


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


class InMemoryEmailSender:
    """Test-only fake: records messages instead of sending them."""

    def __init__(self, config: Settings) -> None:
        if config.environment != "test":
            raise RuntimeError("The in-memory email sender is test-only")
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


class SesEmailSender:
    """Amazon SES sender for the hosted stack. Stub: P4-001 implements delivery."""

    def __init__(self, config: Settings) -> None:
        if not config.email_sender_address:
            raise RuntimeError("SES email requires a sender address")
        self.sender_address = config.email_sender_address
        self.configuration_set = config.ses_configuration_set
        self.region = config.aws_region

    def send(self, message: EmailMessage) -> None:
        raise NotImplementedError("SES delivery is implemented by P4-001")


def configured_email_sender(config: Settings) -> EmailSender | None:
    """The fake in test, SES when a sender address is configured, otherwise no sender."""
    if config.environment == "test":
        return InMemoryEmailSender(config)
    if config.email_sender_address:
        return SesEmailSender(config)
    return None
