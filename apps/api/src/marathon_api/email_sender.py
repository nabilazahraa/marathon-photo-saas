"""Outbound email interface (P4-P6 shared contract). No AWS calls at import time.

Two implementations: an in-memory fake for tests and SES (v2 API) for the hosted stack.
P4-006 supplies the sender address and configuration set through the hosted stack.
P6-011: messages show the product name as the sender's display name. The IAM policies check
ses:FromAddress, which is the address alone, so the display name needs no permission change.
"""

from dataclasses import dataclass, field
from email.utils import formataddr
from functools import lru_cache
from typing import Any, Protocol

from marathon_api.settings import Settings

SENDER_DISPLAY_NAME = "Fotosho"


@dataclass(frozen=True)
class EmailMessage:
    """One message with a plain-text body, and an HTML one when it is given. Recipient, bodies
    and extra headers stay out of repr (and so out of logs)."""

    to: str = field(repr=False)
    subject: str
    text_body: str = field(repr=False)
    # P6-063: where a reply goes, for a help message sent on through our own address.
    reply_to: str | None = field(default=None, repr=False)
    # P6-069: an HTML version, and headers such as List-Unsubscribe.
    html_body: str | None = field(default=None, repr=False)
    headers: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    # P6-069: handed to the provider one time at most. Any other message is handed over again when
    # the answer gets lost. Somebody may then get two copies, which is harmless for a sign-in code.
    once: bool = False

    def __post_init__(self) -> None:
        # Header fields never carry line breaks, whichever SES API P4-001 uses.
        if any(
            c in value for value in (self.to, self.subject, self.reply_to or "") for c in "\r\n"
        ):
            raise ValueError("Email header fields must be single-line")
        if any(
            not value or not value.isascii() or not value.isprintable()
            for header in self.headers
            for value in header
        ):
            raise ValueError("Extra email headers must be printable ASCII")


class EmailDeliveryError(Exception):
    """Generic delivery failure. Never carries the recipient, body or provider response."""


class EmailOutcomeUnknown(EmailDeliveryError):
    """The provider may have the message, because its answer got lost. For `once` messages."""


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


@lru_cache(maxsize=4)
def _ses_client(region: str, once: bool) -> Any:
    import boto3  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]

    return boto3.client(
        "sesv2",
        region_name=region,
        config=Config(
            connect_timeout=3,
            read_timeout=10,
            retries={"max_attempts": 0 if once else 2, "mode": "standard"},
            ignore_configured_endpoint_urls=True,
        ),
    )


def _never_accepted(error: Exception) -> bool:
    """Whether the provider refused the message or never had it. After anything else, such as a
    lost connection or a fault on its side, it may have been sent."""
    from botocore import exceptions as aws  # type: ignore[import-untyped]

    if isinstance(error, aws.ClientError):
        return bool(error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 500) < 500)
    return isinstance(
        error,
        (
            aws.ConnectTimeoutError,
            aws.CredentialRetrievalError,
            aws.EndpointConnectionError,
            aws.NoCredentialsError,
            aws.ParamValidationError,
        ),
    )


class SesEmailSender:
    """Amazon SES sender for the hosted stack. The client is created on first send."""

    def __init__(self, config: Settings, client: Any = None) -> None:
        if not config.email_sender_address:
            raise RuntimeError("SES email requires a sender address")
        self.sender_address = config.email_sender_address
        self.configuration_set = config.ses_configuration_set
        self.region = config.aws_region
        self._client = client

    def send(self, message: EmailMessage) -> None:
        try:
            # Inside the try: formataddr rejects a non-ASCII address, and every
            # failure must surface as the generic delivery error.
            request: dict[str, Any] = {
                "FromEmailAddress": formataddr((SENDER_DISPLAY_NAME, self.sender_address)),
                "Destination": {"ToAddresses": [message.to]},
                "Content": {
                    "Simple": {
                        "Subject": {"Data": message.subject, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": message.text_body, "Charset": "UTF-8"}},
                    }
                },
            }
            simple = request["Content"]["Simple"]
            if message.html_body is not None:
                simple["Body"]["Html"] = {"Data": message.html_body, "Charset": "UTF-8"}
            if message.headers:
                simple["Headers"] = [
                    {"Name": name, "Value": value} for name, value in message.headers
                ]
            if message.reply_to:
                request["ReplyToAddresses"] = [message.reply_to]
            if self.configuration_set:
                request["ConfigurationSetName"] = self.configuration_set
            client = self._client
            if client is None:
                client = _ses_client(self.region, message.once)
        except Exception:  # noqa: BLE001 - an error can echo request fields
            raise EmailDeliveryError() from None
        try:
            client.send_email(**request)
        except Exception as error:  # noqa: BLE001 - botocore errors can echo request fields
            if message.once and not _never_accepted(error):
                raise EmailOutcomeUnknown() from None
            raise EmailDeliveryError() from None


def configured_email_sender(config: Settings) -> EmailSender | None:
    """The fake in test, SES when a sender address is configured, otherwise no sender."""
    if config.environment == "test":
        return InMemoryEmailSender(config)
    if config.email_sender_address:
        return SesEmailSender(config)
    return None
