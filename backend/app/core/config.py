from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/docintel"
    upload_dir: str = "./uploads"
    max_upload_mb: int = 50
    allowed_extensions: tuple = ("pdf", "jpg", "jpeg", "png", "tif", "tiff", "xlsx", "xls", "csv")
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    embedding_dim: int = 256
    ocr_min_chars_per_page: int = 20
    amount_tolerance: float = 0.01
    cors_origins: list[str] = ["http://localhost:5173"]


settings = Settings()
