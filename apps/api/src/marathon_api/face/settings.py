"""Face search settings (environment prefix MARATHON_FACE_). No AWS calls at import time.

The similarity threshold has no default: it is chosen from a measured false-positive rate
and recorded (owner decision, 7 Dec 2026). Until it is set, searches are refused.
"""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class FaceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MARATHON_FACE_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    provider: Literal["disabled", "rekognition"] = "disabled"
    match_threshold: Decimal | None = Field(default=None, ge=50, le=100, decimal_places=2)
    consent_policy_version: str = Field(
        default="face-2026-12-07", pattern=r"^[A-Za-z0-9._-]{1,64}$"
    )
    searches_per_hour: int = Field(default=10, ge=1, le=100)
    enrollments_per_hour: int = Field(default=5, ge=1, le=20)


@lru_cache(maxsize=1)
def face_settings() -> FaceSettings:
    return FaceSettings()
