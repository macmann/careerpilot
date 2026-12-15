from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", env_ignore_empty=True)
    app_name: str = "JobRovo"
    app_env: str = "production"
    app_base_url: str
    app_secret_key: SecretStr
    encryption_key: SecretStr
    database_url: SecretStr
    redis_url: SecretStr
    celery_broker_url: SecretStr | None = None
    celery_result_backend: SecretStr | None = None
    initial_admin_email: str = ""
    initial_admin_password: SecretStr = SecretStr("")
    default_timezone: str = "Europe/Berlin"
    storage_root: str = "/app/storage"
    max_upload_size_mb: int = 20
    document_max_pages: int = Field(default=30, ge=1, le=100)
    document_ocr_pages: int = Field(default=10, ge=0, le=20)
    document_max_pixels: int = Field(default=18_000_000, ge=1_000_000, le=18_000_000)
    document_local_timeout_seconds: int = Field(default=45, ge=5, le=60)
    scheduler_enabled: bool = True
    qa_enabled: bool = False
    qa_target_origin: str = ""
    qa_artifact_root: str = "/app/qa-artifacts"
    qa_scenario_timeout_seconds: int = Field(default=90, ge=15, le=300)
    qa_timeout_seconds: int = Field(default=900, ge=60, le=3600)
    deployed_revision: str = Field(default="unknown", max_length=80)
    application_fixture_enabled: bool = False
    log_level: str = "INFO"
    task_retry_limit: int = Field(default=2, ge=0, le=10)
    task_retry_delay_seconds: int = Field(default=5, ge=1, le=300)
    task_timeout_seconds: int = Field(default=30, ge=15, le=300)

    @model_validator(mode="after")
    def validate_deployment(self):
        origin = urlsplit(self.app_base_url)
        if self.application_fixture_enabled and self.app_env == "production":
            raise ValueError("Application fixtures are restricted to test and development")
        if self.app_env not in {"development", "production", "test"}:
            raise ValueError("APP_ENV must be development, test or production")
        if (
            not origin.hostname
            or origin.scheme not in {"http", "https"}
            or origin.username
            or origin.path
            or origin.query
            or origin.fragment
            or (self.app_env == "production" and origin.scheme != "https")
        ):
            raise ValueError("APP_BASE_URL must be an origin (HTTPS in production)")
        if len(self.app_secret_key.get_secret_value()) < 32:
            raise ValueError("Generate APP_SECRET_KEY with at least 32 random characters")
        try:
            Fernet(self.encryption_key.get_secret_value())
        except (ValueError, TypeError):
            raise ValueError(
                "ENCRYPTION_KEY must be generated with Fernet.generate_key()"
            ) from None
        if not self.database_url.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("DATABASE_URL must use postgresql+psycopg://")
        if not self.redis_url.get_secret_value().startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must use redis:// or rediss://")
        ZoneInfo(self.default_timezone)
        if not 1 <= self.max_upload_size_mb <= 100:
            raise ValueError("MAX_UPLOAD_SIZE_MB must be between 1 and 100")
        return self


def load_config():
    try:
        return Config()
    except Exception as exc:  # noqa: BLE001
        # Pydantic error input can contain credentials. Emit only field names and messages.
        if hasattr(exc, "errors"):
            for error in exc.errors(include_input=False, include_context=False):
                print(f"Configuration error {'.'.join(map(str, error['loc']))}: {error['msg']}")
        else:
            print("Invalid configuration. Verify DEFAULT_TIMEZONE and service URLs.")
        raise SystemExit(1) from None
