from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="HID_")

    app_name: str = "health-id-system"
    app_version: str = "0.2.0"
    environment: str = "synthetic"

    config_dir: Path = Path("configs")
    data_dir: Path = Path("data/synthetic")

    database_url: str | None = None
    allow_real_data: bool = False


settings = Settings()
