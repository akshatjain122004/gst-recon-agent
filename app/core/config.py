"""Application settings, loaded from environment / `.env`. Secrets live only there."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"

    # Runtime connection: the non-owner app role, subject to row-level security.
    database_url: str = "postgresql+psycopg://gst_app:change-me-app@localhost:5432/gst_recon"
    # Migration connection: the owner role. Never used by request handlers.
    migration_database_url: str = (
        "postgresql+psycopg://gst_owner:change-me-owner@localhost:5432/gst_recon"
    )
    # Role that migrations grant table privileges to.
    db_app_role: str = "gst_app"

    redis_url: str = "redis://localhost:6379/0"

    # Uploaded files (2B, purchase registers, bills). Local disk now, S3-compatible later.
    # The default folder is gitignored; real client files must never be committed.
    storage_dir: str = "storage/uploads"
    max_upload_bytes: int = 20 * 1024 * 1024

    jwt_secret: SecretStr = SecretStr("")
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_expire_minutes: int = 480
    # Demo users' password for `make seed` (dev/test databases only).
    dev_seed_password: SecretStr = SecretStr("")

    # LLM provider and region are settings: bills sent to a provider may leave India.
    llm_provider: str = ""
    llm_model: str = ""
    llm_region: str = ""
    llm_api_key: SecretStr = SecretStr("")

    whatsapp_token: SecretStr = SecretStr("")
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: SecretStr = SecretStr("")

    @field_validator("db_app_role")
    @classmethod
    def _plain_identifier(cls, value: str) -> str:
        # Interpolated into GRANT statements in migrations, so keep it a plain identifier.
        if not value.replace("_", "").isalnum() or not value[0].isalpha():
            raise ValueError("db_app_role must be a plain SQL identifier")
        return value

    def require_jwt_secret(self) -> str:
        secret = self.jwt_secret.get_secret_value()
        if len(secret) < 32:
            raise RuntimeError("JWT_SECRET must be set in .env (at least 32 characters)")
        return secret


@lru_cache
def get_settings() -> Settings:
    return Settings()
