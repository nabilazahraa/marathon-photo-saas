"""Server-side Cognito provisioning. Disabled unless configured.

Sends no message unless the invitation email is enabled (owner decision, 12 December 2026):
then Cognito itself emails a new invitee a temporary password. The API sends nothing.

Only supports the approved email-sign-in pool. AdminGetUser resolves the provider's
immutable sub; an email is a provider lookup input, never an application identity.
"""

from typing import Any, Protocol, cast
from uuid import UUID

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

from marathon_api.errors import denied, unavailable
from marathon_api.identity import IdentityProvisioner
from marathon_api.settings import Settings


class CognitoClient(Protocol):
    def admin_get_user(self, **kwargs: Any) -> dict[str, Any]: ...
    def admin_create_user(self, **kwargs: Any) -> dict[str, Any]: ...


class CognitoProvisioner:
    def __init__(self, client: CognitoClient, pool_id: str, *, send_invitation: bool = False):
        self.client = client
        self.pool_id = pool_id
        self.send_invitation = send_invitation

    def ensure_user(self, email_normalized: str) -> str:
        try:
            try:
                user = self.client.admin_get_user(
                    UserPoolId=self.pool_id, Username=email_normalized
                )
            except ClientError as exc:
                if exc.response["Error"]["Code"] != "UserNotFoundException":
                    raise
                try:
                    attributes = [{"Name": "email", "Value": email_normalized}]
                    if self.send_invitation:
                        # Cognito emails a temporary password; signing in with it proves
                        # the address, which later password resets rely on.
                        attributes.append({"Name": "email_verified", "Value": "true"})
                        delivery: dict[str, Any] = {"DesiredDeliveryMediums": ["EMAIL"]}
                    else:
                        delivery = {"MessageAction": "SUPPRESS"}
                    created = self.client.admin_create_user(
                        UserPoolId=self.pool_id,
                        Username=email_normalized,
                        UserAttributes=attributes,
                        ForceAliasCreation=False,
                        **delivery,
                    )
                    # Read the canonical provider username, not an application email match.
                    username = created["User"]["Username"]
                except ClientError as duplicate:
                    if duplicate.response["Error"]["Code"] != "UsernameExistsException":
                        raise
                    username = email_normalized
                user = self.client.admin_get_user(UserPoolId=self.pool_id, Username=username)
            attributes = user["UserAttributes"]
            # Reject duplicate/missing attributes and unusable provider identities.
            attrs = {a["Name"]: a["Value"] for a in attributes}
            if (
                len(attrs) != len(attributes)
                or user.get("Enabled") is not True
                or user.get("UserStatus") not in {"CONFIRMED", "FORCE_CHANGE_PASSWORD"}
                or attrs.get("email", "").strip().lower() != email_normalized
            ):
                raise denied(409)
            subject = attrs["sub"]
            if str(UUID(subject)) != subject:
                raise denied(409)
            return str(subject)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in {
                "AliasExistsException",
                "InvalidParameterException",
            }:
                raise denied(409) from None
            raise unavailable() from None
        except (BotoCoreError, KeyError, TypeError, ValueError):
            raise unavailable() from None


def configured_provisioner(config: Settings) -> IdentityProvisioner | None:
    # Guard BEFORE constructing a client (credential resolution can itself use a network).
    if config.staff_provisioning == "disabled":
        return None
    region, pool = config.cognito_issuer.removeprefix("https://cognito-idp.").split(
        ".amazonaws.com/", 1
    )
    client = cast(
        CognitoClient,
        boto3.client(
            "cognito-idp",
            region_name=region,
            config=Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 2}),
        ),
    )
    return CognitoProvisioner(client, pool, send_invitation=config.staff_invite_email == "cognito")
