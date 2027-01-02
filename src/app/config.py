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
    # Jetson이 키를 보내도록 바뀐 뒤에 켬
    ROBOT_AUTH_REQUIRED: bool = False
    CORS_ORIGINS: list[str] = []
    # TODO: 로봇 수신 기능 연결 후 지도 경로 설정 수정 또는 제거
    MAP_DIRECTORY: Path = Path(__file__).resolve().parents[2] / "maps"


settings = Settings()  # pyright: ignore[reportCallIssue]
