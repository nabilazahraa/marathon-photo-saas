"""Amazon SES (v2) delivery for P4-001. No AWS calls at import time.

After the shared contract merges, email_sender.SesEmailSender.send calls send_via_ses;
until then nothing in the application imports this module. Errors are reduced to one
generic exception: recipient, body, sender and provider responses never reach logs.
"""

from functools import lru_cache
from typing import Any


class SesDeliveryError(Exception):
    """Generic SES failure without recipient, body or provider details."""


@lru_cache(maxsize=4)
def ses_client(region: str) -> Any:
    import boto3  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]

    return boto3.client(
        "sesv2",
        region_name=region,
        config=Config(
            connect_timeout=3,
            read_timeout=10,
            retries={"max_attempts": 2, "mode": "standard"},
            ignore_configured_endpoint_urls=True,
        ),
    )


def send_via_ses(
    client: Any,
    *,
    sender: str,
    configuration_set: str,
    to: str,
    subject: str,
    text_body: str,
) -> None:
    request: dict[str, Any] = {
        "FromEmailAddress": sender,
        "Destination": {"ToAddresses": [to]},
        "Content": {
            "Simple": {
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": text_body, "Charset": "UTF-8"}},
            }
        },
    }
    if configuration_set:
        request["ConfigurationSetName"] = configuration_set
    try:
        client.send_email(**request)
    except Exception:  # noqa: BLE001 - botocore errors can echo request fields
        raise SesDeliveryError() from None
