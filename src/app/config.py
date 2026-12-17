from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROBOT_SIGNAL_TIMEOUT_SECONDS = 5.0
STATUS_SEND_INTERVAL_SECONDS = 0.5
CONTROL_TIMEOUT_SECONDS = 60.0
SESSION_RECHECK_SECONDS = 60.0
MODE_SWITCH_TIMEOUT_SECONDS = 5.0
ROBOT_ID = 101


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    DATABASE_URL: SecretStr
    COOKIE_SECURE: bool = True
    CORS_ORIGINS: list[str] = []
    MAP_DIRECTORY: Path = Path(__file__).resolve().parents[2] / "maps"


settings = Settings()  # pyright: ignore[reportCallIssue]
