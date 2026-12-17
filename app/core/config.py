from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "change-me-in-production-this-is-only-for-local-dev"


class Settings(BaseSettings):
    """Application settings, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Course Enrollment API"
    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./dev.db"
    cors_origins: list[str] = ["http://localhost:4200"]

    jwt_secret: str = Field(default=DEFAULT_JWT_SECRET, min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60

    # A pending enrollment holds a seat for this long while the student pays.
    reservation_minutes: int = 30

    payment_provider: Literal["fake", "izipay"] = "fake"
    fake_payment_secret: str = "fake-payment-secret"

    # Izipay (Krypton REST API V4). Use the TEST credentials from the Izipay back office.
    izipay_api_url: str = "https://api.micuentaweb.pe"
    izipay_shop_id: str = ""
    izipay_password: str = ""
    izipay_public_key: str = ""
    izipay_hmac_key: str = ""

    @model_validator(mode="after")
    def _check_production_safety(self) -> "Settings":
        if self.environment == "production" and self.jwt_secret == DEFAULT_JWT_SECRET:
            raise ValueError("JWT_SECRET must be set in production")
        if self.payment_provider == "izipay":
            missing = [
                name
                for name in ("izipay_shop_id", "izipay_password", "izipay_public_key")
                if not getattr(self, name)
            ]
            if missing:
                raise ValueError(f"Missing Izipay settings: {', '.join(missing).upper()}")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
