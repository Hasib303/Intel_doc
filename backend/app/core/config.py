from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/docintel"
    upload_dir: str = "./uploads"
    max_upload_mb: int = 50
    allowed_extensions: tuple = ("pdf", "jpg", "jpeg", "png", "tif", "tiff", "xlsx", "xls", "csv")
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.8-flash"
    ocr_min_chars_per_page: int = 20
    amount_tolerance: float = 0.01
    cors_origins: list[str] = ["http://localhost:5173"]


settings = Settings()
