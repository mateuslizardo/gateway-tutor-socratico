from functools import lru_cache

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    llm_base_url: AnyHttpUrl
    llm_api_key: SecretStr = Field(min_length=1)
    llm_model: str = Field(min_length=1)
    n: int = Field(default=3, ge=1)
    max_concurrent_requests: int = Field(default=8, ge=1)
    cache_similarity_threshold: float = Field(default=0.9, ge=0, le=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
