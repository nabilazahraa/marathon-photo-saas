from typing import Literal
from urllib.parse import urlparse

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MARATHON_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    environment: Literal["development", "test", "production"] = "development"
    app_dsn: SecretStr
    identity_dsn: SecretStr
    cognito_issuer: str = ""
    cognito_client_id: str = ""
    locator_keys: dict[str, SecretStr]
    locator_active_kid: str = "local"
    allowed_origin: str = "http://localhost:3000"

    @model_validator(mode="after")
    def validate_security(self) -> "Settings":
        for dsn in (self.app_dsn, self.identity_dsn):
            parsed = urlparse(
                dsn.get_secret_value().replace("postgresql+psycopg://", "postgresql://")
            )
            if parsed.scheme != "postgresql" or not parsed.username:
                raise ValueError("PostgreSQL LOGIN credentials are required")
            if parsed.username in {"postgres", "marathon_bootstrap", "marathon_owner"}:
                raise ValueError("Privileged database users are forbidden")
        if self.app_dsn == self.identity_dsn:
            raise ValueError("Identity and tenant credentials must be separate")
        if self.locator_active_kid not in self.locator_keys:
            raise ValueError("Active locator key is missing")
        if any(len(key.get_secret_value().encode()) < 32 for key in self.locator_keys.values()):
            raise ValueError("Locator keys must contain at least 32 bytes")
        if self.cognito_issuer and not self.cognito_issuer.startswith("https://cognito-idp."):
            raise ValueError("A Cognito HTTPS issuer is required")
        if self.environment == "production" and not (
            self.cognito_issuer and self.cognito_client_id
        ):
            raise ValueError("Production requires Cognito configuration")
        return self
