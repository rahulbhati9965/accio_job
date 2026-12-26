from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    port: int = 8000
    instance_id: str = "api-1"
    cors_origin: str = "http://localhost:5173"

    database_url: str = "postgresql+asyncpg://krikbuzz:krikbuzz@localhost:5433/krikbuzz"
    redis_url: str = "redis://localhost:6379"

    @field_validator("database_url", mode="after")
    @classmethod
    def normalize_async_db_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return "postgresql+asyncpg://" + value.removeprefix("postgres://")
        if value.startswith("postgresql://"):
            return "postgresql+asyncpg://" + value.removeprefix("postgresql://")
        return value

    jwt_secret: str = "dev-krikbuzz-super-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 24

    admin_email: str = "admin@krikbuzz.live"
    admin_password: str = "Admin@12345"
    admin_name: str = "Match Admin"

    demo_match_id: str = "demo"
    simulator_enabled: bool = True
    simulator_interval_seconds: float = 2.5
    demo_overs_per_innings: int = 5

    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "llama-3.1-8b-instant"
    openrouter_api_key: str = ""
    openrouter_model: str = "google/gemini-2.0-flash-001"

    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:admin@krikbuzz.live"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origin.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
