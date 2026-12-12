from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


class WorkerSettings(BaseSettings):
    """Separate worker configuration; never requires API/identity credentials."""

    model_config = SettingsConfigDict(
        env_prefix="MARATHON_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    worker_dsn: SecretStr
    originals_bucket: str = Field(default="", repr=False)
    aws_region: str = "us-east-1"
    worker_queue_url: str = ""
    worker_queue_arn: str = ""
    worker_dlq_url: str = ""
    worker_dlq_arn: str = ""
    worker_lease_seconds: int = Field(default=150, ge=1, le=600)
    worker_max_attempts: int = Field(default=5, ge=1, le=5)
    worker_backoff_seconds: int = Field(default=5, ge=1, le=43200)
    worker_backoff_cap_seconds: int = Field(default=300, ge=1, le=43200)

    @model_validator(mode="after")
    def valid_backoff(self) -> "WorkerSettings":
        if self.worker_backoff_seconds > self.worker_backoff_cap_seconds:
            raise ValueError("Invalid worker backoff configuration")
        return self

    @field_validator("worker_dsn")
    @classmethod
    def scoped_postgresql_dsn(cls, value: SecretStr) -> SecretStr:
        parsed = urlparse(
            value.get_secret_value().replace("postgresql+psycopg://", "postgresql://")
        )
        if parsed.scheme != "postgresql" or not parsed.username:
            raise ValueError("PostgreSQL LOGIN credentials are required")
        if parsed.username in {"postgres", "marathon_bootstrap", "marathon_owner"}:
            raise ValueError("Privileged database users are forbidden")
        return value


# Fields only code may set: never read from the environment, .env or secret files.
CODE_ONLY_FIELDS = frozenset({"staff_provisioning_dev_stack"})


class _CodeOnlyFields(PydanticBaseSettingsSource):
    """Wraps an environment-like source and drops the code-only fields from what it reads."""

    def __init__(self, source: PydanticBaseSettingsSource):
        super().__init__(source.settings_cls)
        self.source = source

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        return self.source.get_field_value(field, field_name)

    def __call__(self) -> dict[str, Any]:
        return {k: v for k, v in self.source().items() if k not in CODE_ONLY_FIELDS}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MARATHON_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    environment: Literal["development", "test", "production"] = "development"
    app_dsn: SecretStr
    worker_queue_url: str = Field(default="", repr=False)
    identity_dsn: SecretStr
    # Public discovery principal (P2-012). Optional: public routes return 503 without it.
    public_dsn: SecretStr | None = None
    cognito_issuer: str = ""
    cognito_client_id: str = ""
    staff_provisioning: Literal["disabled", "cognito"] = "disabled"
    # Owner decision 12 December 2026: the hosted development stack may provision invited
    # staff in its Cognito pool. Only code can set it (the hosted runtime passes it as an
    # argument); environment variables, .env and secret files are ignored for it (see
    # below), so no configuration file can enable development provisioning. Production
    # still allows provisioning as before. Never allowed in test.
    staff_provisioning_dev_stack: bool = False
    # "cognito" lets Cognito email the invitee a temporary password (an outbound message);
    # "suppress" creates the user silently, so someone must set a password for them.
    staff_invite_email: Literal["suppress", "cognito"] = "suppress"
    locator_keys: dict[str, SecretStr]
    locator_active_kid: str = "local"
    allowed_origin: str = "http://localhost:3000"
    # S9 local branding wiring remains unchanged. New scoped consumers use create_storage.
    branding_storage_dir: str = ""
    object_storage_backend: Literal["local", "s3"] = "local"
    upload_role_arn: str = Field(default="", repr=False)
    # P5-003/P5-007: role the API assumes to sign entitled original downloads. Unset: the
    # hosted stack answers 503 for downloads (the API's own role cannot read originals).
    download_role_arn: str = Field(default="", repr=False)
    originals_bucket: str = Field(default="", repr=False)
    previews_bucket: str = Field(default="", repr=False)
    aws_region: str = "us-east-1"
    # P4-P6 shared contract: outbound email (SES on the hosted stack, values from P4-006).
    # Empty sender address means no sender is configured outside test.
    email_sender_address: str = ""
    ses_configuration_set: str = ""
    # P4-001: shared secret proving that a forwarded participant source address comes from
    # the Next.js server (owner decision 7 December 2026). Unset: the connected peer is the
    # rate-limit source. Value supplied by the hosted stack (P4-006).
    participant_proxy_secret: SecretStr | None = Field(default=None, repr=False)
    # P5-002: test-mode payments (no money moves). Allowed only in test or on a development
    # stack; refused in production. On a development stack it selects the PayFast simulation
    # (P5-012); automated tests install their adapter themselves.
    payment_test_mode: bool = False

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            _CodeOnlyFields(env_settings),
            _CodeOnlyFields(dotenv_settings),
            _CodeOnlyFields(file_secret_settings),
        )

    @field_validator("email_sender_address")
    @classmethod
    def sender_address(cls, value: str) -> str:
        import re

        if value and not re.fullmatch(r"[^@\s<>\"',;]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", value):
            raise ValueError("A plain sender email address is required")
        return value

    @field_validator("ses_configuration_set")
    @classmethod
    def configuration_set(cls, value: str) -> str:
        import re

        if value and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise ValueError("Invalid SES configuration set name")
        return value

    @field_validator("upload_role_arn")
    @classmethod
    def upload_role(cls, value: str) -> str:
        import re

        if value and not re.fullmatch(
            r"arn:aws:iam::[0-9]{12}:role/marathon-photo/dev/MarathonPhotoDev-Upload", value
        ):
            raise ValueError("A fixed development upload role is required")
        return value

    @field_validator("download_role_arn")
    @classmethod
    def download_role(cls, value: str) -> str:
        import re

        if value and not re.fullmatch(
            r"arn:aws:iam::[0-9]{12}:role/marathon-photo/dev/MarathonPhotoDev-Download", value
        ):
            raise ValueError("A fixed development download role is required")
        return value

    @field_validator("participant_proxy_secret", mode="before")
    @classmethod
    def proxy_secret(cls, value: object) -> object:
        if value in ("", None):
            return None
        if not isinstance(value, str) or len(value.encode()) < 32:
            raise ValueError("The participant proxy secret must contain at least 32 bytes")
        return value

    @field_validator("public_dsn", mode="before")
    @classmethod
    def empty_public_dsn_is_unset(cls, value: object) -> object:
        # Compose passes an empty string when the optional variable is unset.
        return None if value == "" else value

    @model_validator(mode="after")
    def validate_security(self) -> "Settings":
        dsns = [self.app_dsn, self.identity_dsn] + ([self.public_dsn] if self.public_dsn else [])
        for dsn in dsns:
            parsed = urlparse(
                dsn.get_secret_value().replace("postgresql+psycopg://", "postgresql://")
            )
            if parsed.scheme != "postgresql" or not parsed.username:
                raise ValueError("PostgreSQL LOGIN credentials are required")
            if parsed.username in {"postgres", "marathon_bootstrap", "marathon_owner"}:
                raise ValueError("Privileged database users are forbidden")
        if len({dsn.get_secret_value() for dsn in dsns}) != len(dsns):
            raise ValueError("Identity, tenant and public credentials must be separate")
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
        if self.environment == "production" and self.branding_storage_dir:
            raise ValueError("Local branding storage is not allowed in production")
        if self.object_storage_backend == "s3":
            import re

            if self.branding_storage_dir:
                raise ValueError("Select a single object storage backend")
            if self.originals_bucket == self.previews_bucket or not all(
                re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket)
                for bucket in (self.originals_bucket, self.previews_bucket)
            ):
                raise ValueError("Separate private S3 bucket configuration is required")
            if not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-\d", self.aws_region):
                raise ValueError("AWS region configuration is required")
        if self.payment_test_mode and self.environment == "production":
            raise ValueError("The test payment adapter is not allowed in production")
        if self.ses_configuration_set and not self.email_sender_address:
            raise ValueError("An SES configuration set requires a sender address")
        if self.staff_provisioning == "cognito":
            import re

            allowed = self.environment == "production" or (
                self.environment == "development" and self.staff_provisioning_dev_stack
            )
            if not allowed or not re.fullmatch(
                r"https://cognito-idp\.([a-z0-9-]+)\.amazonaws\.com/\1_[A-Za-z0-9]+",
                self.cognito_issuer,
            ):
                raise ValueError(
                    "Cognito provisioning requires production or the hosted development stack "
                    "and a fixed pool issuer"
                )
        elif self.staff_invite_email != "suppress":
            raise ValueError("Cognito invitation email requires Cognito provisioning")
        return self
