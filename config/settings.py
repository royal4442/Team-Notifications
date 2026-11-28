"""Centralised application settings.

Values are read from environment variables (or a local ``.env`` file) so that
secrets such as client secrets and API keys are never hardcoded in source.
"""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "Teams Notification Integration"
    app_env: str = "local"
    app_version: str = "0.1.0"
    log_level: str = "INFO"
    log_dir: Path = PROJECT_ROOT / "logs"

    # Inbound authentication for external systems calling our webhook
    inbound_api_key: Optional[SecretStr] = None

    # Microsoft Entra ID / Teams (wired up in later phases)
    azure_tenant_id: Optional[str] = None
    azure_client_id: Optional[str] = None
    azure_client_secret: Optional[SecretStr] = None
    teams_team_id: Optional[str] = None

    routing_config_path: Path = PROJECT_ROOT / "config" / "routing_config.json"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (one per process)."""
    return Settings()
