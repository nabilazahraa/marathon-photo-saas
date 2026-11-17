"""Generate local-only random credentials without printing them or replacing an existing .env."""

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    passwords = {
        name: secrets.token_urlsafe(32)
        for name in ("bootstrap", "app", "identity", "worker", "public")
    }
    lines = ["# Generated local-only credentials. Never commit this file."]
    for role, password in passwords.items():
        lines.append(f"MARATHON_{role.upper()}_PASSWORD={password}")
    lines.append(
        "MARATHON_BOOTSTRAP_DSN=postgresql://marathon_bootstrap:"
        f"{passwords['bootstrap']}@127.0.0.1:55433/postgres"
    )
    for role in ("app", "identity", "public"):
        for prefix, host in [("", "127.0.0.1"), ("CONTAINER_", "db")]:
            port = 5432 if host == "db" else 55433
            lines.append(
                f"MARATHON_{prefix}{role.upper()}_DSN=postgresql+psycopg://"
                f"marathon_{role}:{passwords[role]}@{host}:{port}/marathon_photo_dev"
            )
    lines.extend(
        [
            "MARATHON_ENVIRONMENT=development",
            'MARATHON_LOCATOR_KEYS={"local":"' + secrets.token_urlsafe(48) + '"}',
            "MARATHON_LOCATOR_ACTIVE_KID=local",
            "MARATHON_COGNITO_ISSUER=",
            "MARATHON_COGNITO_CLIENT_ID=",
            "MARATHON_ALLOWED_ORIGIN=http://localhost:3000",
        ]
    )
    try:
        fd = os.open(ROOT / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SystemExit(".env already exists; it was left unchanged") from None
    with os.fdopen(fd, "w") as output:
        output.write("\n".join(lines) + "\n")
    print("Created private .env with random local credentials; configure Cognito when available.")


if __name__ == "__main__":
    main()
