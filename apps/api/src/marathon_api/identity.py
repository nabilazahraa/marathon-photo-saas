"""Identity-provider provisioning (P2-019).

Dashboard login and provisioning are separate. Without an enabled adapter, all email-driven
invitations return 503, including emails already in app_users. Tests inject a fake.
A provisioner must never send messages unless outbound delivery is explicitly authorized.
"""

from typing import Protocol


class IdentityProvisioner(Protocol):
    def ensure_user(self, email_normalized: str) -> str:
        """Create or find the identity-provider user and return its verified subject."""
        ...
