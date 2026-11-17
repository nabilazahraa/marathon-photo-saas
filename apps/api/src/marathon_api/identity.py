"""Identity-provider provisioning (S13).

The dashboard login mechanism is undecided, so no real provisioner exists yet. Without
one, inviting an email that has no app_users row returns 503. Tests inject a fake.
A provisioner must never send messages unless outbound delivery is explicitly authorized.
"""

from typing import Protocol


class IdentityProvisioner(Protocol):
    def ensure_user(self, email_normalized: str) -> str:
        """Create or find the identity-provider user and return its verified subject."""
        ...
