from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="HID_",
        extra="ignore",
    )

    app_name: str = "health-id-system"
    app_version: str = "0.2.0"
    environment: str = "synthetic"

    config_dir: Path = Path("configs")
    data_dir: Path = Path("data/synthetic")
    datasets_dir: Path = Path("/home/pavel/Стажировка/datasets/health_id")
    models_dir: Path | None = None

    database_url: str | None = None
    allow_real_data: bool = False

    jwt_secret: str = "ukz17-dev-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    jwt_issuer: str = "ukz17"

    evidence_encryption_key: str | None = None
    max_upload_mb: int = 250
    retention_cleanup_interval_s: int = 900
    ml_max_concurrency: int = 2
    ml_queue_timeout_s: float = 10.0
    api_rate_limit_per_min: int = 300
    verify_rate_limit_per_min: int = 30

    @property
    def resolved_models_dir(self) -> Path:
        return self.models_dir or (self.datasets_dir / "models")


settings = Settings()
