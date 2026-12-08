from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_path: str = "data/large.jsonl"
    log_level: str = "INFO"
    batch_size: int = 500
    api_base_url: str = ""
    api_token: str = ""
    db_path: str = "sqlite:///./exchangetracker.db"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/exchangetracker"


def mask(secret: str) -> str:
    """Лишає видимими лише останні чотири символи."""
    if len(secret) <= 4:
        return "****"
    return "*" * (len(secret) - 4) + secret[-4:]


settings = Settings()
