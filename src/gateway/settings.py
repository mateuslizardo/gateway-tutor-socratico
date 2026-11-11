from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Raiz do repositório (src/gateway/settings.py -> sobe três níveis).
# Usada para achar o .env e resolver caminhos relativos, de modo que o
# gateway funcione independentemente da pasta de onde for executado.
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Servidor de LLMs do laboratório (API compatível com OpenAI)
    llm_base_url: AnyHttpUrl
    llm_api_key: SecretStr = Field(min_length=1)
    llm_model: str = Field(min_length=1)
    llm_ca_cert_path: Path = Path("fullchain.pem")
    llm_timeout_seconds: float = Field(default=120, gt=0)
    max_context_tokens: int = Field(default=32768, ge=1)

    # Gateway
    gateway_host: str = "0.0.0.0"
    gateway_port: int = Field(default=8000, ge=1, le=65535)

    # Fila
    max_concurrent_requests: int = Field(default=8, ge=1)
    queue_policy: Literal["fifo", "priority"] = "fifo"

    # Domínios: parâmetros próprios de cada um
    redes_temperature: float = Field(default=0.3, ge=0, le=2)
    redes_max_tokens: int = Field(default=1024, ge=1)
    programacao_temperature: float = Field(default=0.2, ge=0, le=2)
    programacao_max_tokens: int = Field(default=1024, ge=1)

    # Filtro de saída: máximo de linhas de código somadas na resposta
    max_code_lines: int = Field(default=3, ge=0)

    # Cache semântico
    cache_similarity_threshold: float = Field(default=0.9, ge=0, le=1)

    # Métricas e log auditável
    metrics_csv_path: Path = Path("data/metricas.csv")
    audit_log_path: Path = Path("data/auditoria.log")

    @field_validator("llm_ca_cert_path", "metrics_csv_path", "audit_log_path")
    @classmethod
    def resolve_relative_to_project(cls, path: Path) -> Path:
        """Caminhos relativos são interpretados a partir da raiz do projeto."""
        return path if path.is_absolute() else PROJECT_ROOT / path


@lru_cache
def get_settings() -> Settings:
    return Settings()
