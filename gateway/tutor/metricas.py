"""Callback de métricas: uma linha de CSV por requisição, a partir do que o LiteLLM já mede.

Declarado em gateway/config.yaml como `callbacks: tutor.metricas.metricas_csv`. O LiteLLM chama
async_log_success_event ao fim de cada resposta (no streaming, depois do último chunk) com o
`standard_logging_object`, que traz início, fim, instante do primeiro token e contagem de tokens.
"""

import csv
import os
from datetime import datetime, timezone
from pathlib import Path

from litellm.integrations.custom_logger import CustomLogger

COLUNAS = [
    "quando", "request_id", "dominio", "modelo", "stream", "status", "bloqueio", "fila_s",
    "ttft_ms", "latencia_ms", "tokens_entrada", "tokens_saida", "cache_hit", "chave", "erro",
]


class MetricasCSV(CustomLogger):
    def __init__(self, caminho: str | None = None):
        super().__init__()
        self.caminho = Path(caminho or os.environ.get("TUTOR_METRICS_CSV", "dados/metricas.csv"))

    def _linha(self, kwargs: dict, status: str, erro: str = "") -> dict:
        padrao = kwargs.get("standard_logging_object") or {}
        metadata = (kwargs.get("litellm_params") or {}).get("metadata") or {}
        inicio = padrao.get("startTime")
        primeiro = padrao.get("completionStartTime")
        fim = padrao.get("endTime")
        return {
            "quando": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "request_id": metadata.get("tutor_id", ""),
            "dominio": metadata.get("tutor_dominio", ""),
            "modelo": padrao.get("model_group") or kwargs.get("model", ""),
            "stream": bool(padrao.get("stream") if padrao.get("stream") is not None else kwargs.get("stream")),
            "status": status,
            "bloqueio": metadata.get("tutor_bloqueio", ""),
            "fila_s": metadata.get("tutor_fila_s", ""),
            "ttft_ms": round((primeiro - inicio) * 1000, 1) if inicio and primeiro else "",
            "latencia_ms": round((fim - inicio) * 1000, 1) if inicio and fim else "",
            "tokens_entrada": padrao.get("prompt_tokens", ""),
            "tokens_saida": padrao.get("completion_tokens", ""),
            "cache_hit": padrao.get("cache_hit", ""),
            "chave": (padrao.get("metadata") or {}).get("user_api_key_alias") or "",
            "erro": erro[:200],
        }

    def _gravar(self, linha: dict) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        novo = not self.caminho.exists()
        with self.caminho.open("a", newline="", encoding="utf-8") as arquivo:
            escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS)
            if novo:
                escritor.writeheader()
            escritor.writerow(linha)

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self._gravar(self._linha(kwargs, "sucesso"))

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        excecao = kwargs.get("exception")
        self._gravar(self._linha(kwargs, "erro", erro=f"{type(excecao).__name__}: {excecao}" if excecao else ""))


metricas_csv = MetricasCSV()
