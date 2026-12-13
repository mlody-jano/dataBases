from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://archive:archive@localhost:5432/archive"
    db_pool_min: int = 1
    db_pool_max: int = 10

    # brak wartości domyślnej: aplikacja nie wystartuje bez jawnie ustawionego sekretu
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    upload_dir: Path = Path("/data/files")
    max_upload_mb: int = 50  # WNF.02

    ocr_language: str = "pol"
    ocr_timeout_seconds: int = 900

    watermark_font_path: str = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

    @field_validator("jwt_secret")
    @classmethod
    def _secret_long_enough(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("JWT_SECRET musi mieć co najmniej 32 znaki")
        return v


settings = Settings()
